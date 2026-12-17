'use client';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { useEffect, useCallback, useState, FormEvent, ReactNode } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  Box,
  Check,
  ChevronRight,
  CircleAlert,
  Database,
  Download,
  FileText,
  History,
  Layers,
  RefreshCw,
  Upload,
} from 'lucide-react';
import { isAxiosError } from 'axios';
import { api } from '@/lib/api';
import s from './studio.module.scss';

type Rule = { name: string; field: string; rawUnit: string };
type Source = {
  id: number;
  kind: string;
  externalSpace: string;
  selection: string[];
  mode: string;
  nextCheck?: string;
  lastCheck?: string;
  mappings: { version: number; rules: Rule[] }[];
};
type Item = { number: string; name: string; version: string; status: string };
type Revision = {
  revisionId: number;
  state: string;
  version: string;
  profile: number;
  createdAt: string;
  title: string;
  files: { role: string; origin: string; unchanged: boolean; name: string; sha256: string }[];
  attributes: {
    name: string;
    unit: string;
    value: string;
    before?: string;
    field: string;
    rawValue: string;
    rawUnit: string;
  }[];
};
type Product = {
  id: number;
  code: string;
  erp?: string;
  publicationId: number | null;
  revisions: Revision[];
};
type Run = {
  id: number;
  mode: string;
  stage: string;
  state: string;
  problem?: { product: string; fix: string; reason: string; stage: string };
  bytes: number;
  requests: number;
  createdAt: string;
  result: { code: string; version: string; duplicate: boolean; reused: boolean }[];
};
type Dashboard = { site: string; slug: string; sources: Source[]; products: Product[]; runs: Run[] };
const labels: Record<string, string> = {
  PUBLISHED: 'Опубликована',
  READY: 'На проверке',
  REJECTED: 'Отклонена',
  WITHDRAWN: 'Заменена',
  FAILED: 'Ошибка',
  QUEUED: 'В очереди',
  RUNNING: 'В работе',
  DONE: 'Готово',
  MANUAL: 'Вручную',
  A2: 'Опрос API',
  A3: 'События и сверка',
  A1: 'Импорт ZIP',
  VERIFY: 'Проверка',
  STORE: 'Запись файлов',
  FETCH: 'Получение',
  DISCOVER: 'Сверка',
  RECORD: 'Сохранение',
  CONVERT: 'Преобразование STEP',
  VALIDATE_GLB: 'Проверка GLB',
  PACKAGE: 'Проверка ZIP',
  AUTH: 'Авторизация',
  CACHE: 'Проверка готовой модели',
  QUEUE: 'Очередь',
};
const when = (x?: string) =>
  x
    ? new Date(x).toLocaleString('ru-RU', {
        day: '2-digit',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      })
    : '—';
const tabs = [
  { name: 'Изделия', icon: Box },
  { name: 'Подключения', icon: Database },
  { name: 'Обновления', icon: RefreshCw },
  { name: 'Публикации', icon: Layers },
];
const form = (e: FormEvent<HTMLFormElement>) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget));
};
function Status({ value }: { value: string }) {
  return (
    <span className={s.pill} data-state={value}>
      {labels[value] || value}
    </span>
  );
}
function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={s.panel}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}
const failure = (e: unknown) =>
  isAxiosError(e) && e.response?.data?.message
    ? [e.response.data.message, e.response.data.fix].filter(Boolean).join(' ')
    : 'Не удалось выполнить действие. Проверьте подключение и повторите попытку.';
export default function Engineering() {
  const id = useParams().id;
  const url = '/engineering/sites/' + id;
  const [data, set] = useState<Dashboard>(),
    [tab, go] = useState(0),
    [selected, select] = useState<number>(),
    [version, view] = useState<number>();
  const [items, list] = useState<Item[]>([]),
    [selection, choose] = useState<string[]>([]);
  const [busy, lock] = useState(false),
    [message, notify] = useState(''),
    [problem, fail] = useState('');
  const load = useCallback(async () => {
    const response = (await api.get<Dashboard>(url)).data;
    set(response);
    return response;
  }, [url]);
  useEffect(() => {
    load()
      .then((d) => choose(d.sources.find((x) => x.kind === 'PDM')?.selection || []))
      .catch((e) => fail(failure(e)));
  }, [load]);
  const pdm = data?.sources.find((x) => x.kind === 'PDM'),
    erp = data?.sources.find((x) => x.kind === 'ERP');
  const running = data?.runs.some((x) => ['QUEUED', 'RUNNING'].includes(x.state));
  useEffect(() => {
    if (!running && !pdm?.nextCheck) return;
    const t = setInterval(() => load().catch((e) => fail(failure(e))), running ? 1200 : 10000);
    return () => clearInterval(t);
  }, [running, load, pdm?.nextCheck]);
  async function action(fn: () => Promise<unknown>, ok = '') {
    if (busy) return;
    lock(true);
    notify('');
    fail('');
    try {
      await fn();
      await load();
      if (ok) notify(ok);
    } catch (e) {
      fail(failure(e));
    } finally {
      lock(false);
    }
  }
  function job(b: object) {
    void action(async () => {
      const r = await api.post(url + '/runs', b);
      notify('Задание № ' + r.data.id + ' принято.');
      go(2);
    });
  }
  function decision(r: Revision, verb: string) {
    void action(
      async () => {
        if (!product || !product.revisions.includes(r)) throw new Error('Список редакций изменился.');
        await api.post(url + '/revisions/' + r.revisionId + '/' + verb, {
          expectedPublicationId: product.publicationId,
        });
        view(undefined);
      },
      verb === 'reject' ? 'Кандидат отклонён.' : 'Редакция ' + r.version + ' опубликована на сайте.',
    );
  }
  const product = data?.products.find((x) => x.id === selected) || data?.products[0];
  const current = product?.revisions.find((r) => r.state === 'PUBLISHED');
  const rev =
    product?.revisions.find((r) => r.revisionId === version) ||
    product?.revisions.find((r) => r.state === 'READY') ||
    current ||
    product?.revisions[0];
  const rules = pdm?.mappings[0];
  const ready = data?.products.filter((p) => p.revisions.some((r) => r.state === 'READY')).length;
  const names = Array.from(new Set(items.map((i) => i.number)));
  return (
    <main className={s.shell}>
      <div className={s.wrap}>
        <Link href={'/sites/settings/' + id} className={s.back}>
          <ArrowLeft size={15} />
          {data?.site || 'Страницы сайта'}
        </Link>
        <div className={s.top}>
          <div>
            <h1>Инженерный каталог</h1>
            <p>
              Изделий · {data?.products.length || 0}　На проверке · {ready || 0} ·{' '}
              {pdm ? labels[pdm.mode] : 'Источник не подключён'}
            </p>
          </div>
          {pdm ? (
            <button className={s.primary} disabled={busy || running} onClick={() => job({})}>
              <RefreshCw size={16} />
              {running ? 'Получаем данные…' : 'Сверить с PDM'}
            </button>
          ) : (
            <button className={s.primary} onClick={() => go(1)}>
              Подключить PDM <ArrowRight size={16} />
            </button>
          )}
        </div>
        <nav className={s.nav}>
          {tabs.map((t, i) => (
            <button
              aria-pressed={tab === i}
              key={i}
              onClick={() => {
                go(i);
                notify('');
                fail('');
              }}
            >
              <t.icon size={17} />
              {t.name}
            </button>
          ))}
        </nav>
        {problem && (
          <div role="alert" className={s.error}>
            <CircleAlert size={17} />
            {problem}
          </div>
        )}
        {message && (
          <div role="status" className={s.notice}>
            <Check size={17} />
            {message}
          </div>
        )}
        {!data && !problem && <p>Загружаем каталог…</p>}
        {data && tab === 0 && (
          <div className={s.split}>
            <section className={s.menu}>
              <h2>Изделия</h2>
              {data.products.map((p) => {
                const published = p.revisions.find((r) => r.state === 'PUBLISHED');
                return (
                  <button
                    key={p.id}
                    aria-pressed={p.id === product?.id}
                    onClick={() => {
                      select(p.id);
                      view(undefined);
                    }}
                  >
                    <Box size={19} />
                    <span>
                      <b>{p.code}</b>
                      <small>
                        {published ? 'На сайте ' + published.version : 'Нет публикации'}
                        {p.revisions.some((x) => x.state === 'READY') ? ' · Новая' : ''}
                      </small>
                    </span>
                    <ChevronRight size={16} />
                  </button>
                );
              })}
              <button onClick={() => go(1)}>
                <Database size={16} />
                Выбрать в PDM
              </button>
            </section>
            {product && rev ? (
              <div className={s.stack}>
                <div className={s.panel}>
                  <div className={s.row}>
                    <div>
                      <h2>{rev.title}</h2>
                      <p>
                        Профиль {rev.profile} · {when(rev.createdAt)}
                      </p>
                    </div>
                    <Status value={rev.state} />
                  </div>
                  <div className={s.versions}>
                    <History size={17} />
                    {product.revisions.map((r) => (
                      <button
                        aria-pressed={r.revisionId === rev.revisionId}
                        key={r.revisionId}
                        onClick={() => view(r.revisionId)}
                      >
                        {r.version}
                      </button>
                    ))}
                  </div>
                  <div className={s.table}>
                    <table>
                      <thead>
                        <tr>
                          <th>Характеристика</th>
                          <th>На сайте {current?.version}</th>
                          <th>Выбрана {rev.version}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rev.attributes.map((a) => (
                          <tr key={a.name} data-changed={a.value !== a.before && !!a.before}>
                            <td>
                              {a.name}
                              <small>
                                {a.field} · {a.rawValue} {a.rawUnit}
                              </small>
                            </td>
                            <td>{a.before ? a.before + ' ' + a.unit : '—'}</td>
                            <td>
                              <b>
                                {a.value} {a.unit}
                              </b>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <h3>Файлы выпуска</h3>
                  {rev.files.map((f) => (
                    <div className={s.file} key={f.role}>
                      <FileText size={18} />
                      <span title={f.origin}>
                        {f.name}
                        <small>SHA-256 · {f.sha256.slice(0, 14)}</small>
                      </span>
                      <b>{!current ? 'Новый' : f.unchanged ? 'Без изменений' : 'Заменён'}</b>
                    </div>
                  ))}
                  <div className={s.buttons}>
                    {rev.state === 'READY' && (
                      <>
                        <button disabled={busy} onClick={() => decision(rev, 'reject')}>
                          Отклонить
                        </button>
                        <button
                          className={s.primary}
                          disabled={busy}
                          onClick={() => decision(rev, 'publish')}
                        >
                          <Check size={16} />
                          Утвердить и опубликовать {rev.version}
                        </button>
                      </>
                    )}
                    {rev.state === 'WITHDRAWN' && (
                      <button disabled={busy} onClick={() => decision(rev, 'restore')}>
                        Восстановить {rev.version}
                      </button>
                    )}
                  </div>
                </div>
                {erp && (
                  <Panel title="Номенклатура ERPNext">
                    {product.erp ? (
                      <p>Связано с {product.erp}</p>
                    ) : (
                      <form
                        className={s.form}
                        onSubmit={(e) => {
                          const b = form(e);
                          void action(
                            () => api.post(url + '/products/' + product.id + '/erp', b),
                            'Связь сохранена.',
                          );
                        }}
                      >
                        <label>
                          Код позиции
                          <input name="code" required placeholder="PUMP-100" />
                        </label>
                        <button disabled={busy}>Связать позицию</button>
                      </form>
                    )}
                  </Panel>
                )}
              </div>
            ) : (
              <Panel title="Здесь появятся изделия">
                <p>
                  Подключите рабочую область DocDokuPLM и выберите выпущенные изделия. После получения
                  можно будет проверить состав и подтвердить публикацию.
                </p>
                <button onClick={() => go(1)}>
                  К источникам <ArrowRight size={15} />
                </button>
              </Panel>
            )}
          </div>
        )}
        {data && tab === 1 && (
          <div className={s.columns}>
            <div className={s.stack}>
              <Panel title="DocDokuPLM">
                {pdm && <p>Рабочая область {pdm.externalSpace} · Только чтение</p>}
                <details open={!pdm}>
                  <summary>{pdm ? 'Обновить доступ' : 'Служебная учётная запись'}</summary>
                  <form
                    className={s.form}
                    onSubmit={(e) => {
                      const b = form(e);
                      void action(
                        async () => list((await api.post(url + '/pdm', b)).data.items),
                        'Подключение проверено.',
                      );
                    }}
                  >
                    <label>
                      Рабочая область
                      <input name="space" defaultValue={pdm?.externalSpace} required />
                    </label>
                    <label>
                      Логин
                      <input autoComplete="off" name="login" required />
                    </label>
                    <label>
                      Пароль
                      <input type="password" name="password" autoComplete="new-password" required />
                    </label>
                    <button className={s.primary} disabled={busy}>
                      Проверить и подключить
                    </button>
                  </form>
                </details>
                {pdm && (
                  <>
                    <button
                      disabled={busy}
                      onClick={() => action(async () => list((await api.get(url + '/items')).data))}
                    >
                      Показать изделия PDM
                    </button>
                    {names.map((n) => (
                      <div className={s.file} key={n}>
                        <input
                          type="checkbox"
                          aria-label={n}
                          checked={selection.includes(n)}
                          onChange={(e) =>
                            choose(
                              e.target.checked ? [...selection, n] : selection.filter((x) => x !== n),
                            )
                          }
                        />
                        <b>{n}</b>
                        {items
                          .filter((i) => i.number === n)
                          .map((i) => (
                            <button
                              key={i.version}
                              disabled={busy || i.status !== 'RELEASED'}
                              onClick={() => job({ code: n, release: i.version })}
                            >
                              {i.status === 'RELEASED'
                                ? 'Получить ' + i.version
                                : i.version + ' · В работе'}
                            </button>
                          ))}
                      </div>
                    ))}
                    <p>
                      Без отметок обрабатываются все выпущенные изделия. Разовая загрузка по кнопке
                      доступна отдельно.
                    </p>
                    <form
                      className={s.form}
                      onSubmit={(e) => {
                        const b = form(e);
                        void action(
                          () => api.put(url + '/schedule', { ...b, selection }),
                          'Режим сохранён.',
                        );
                      }}
                    >
                      <label>
                        Режим обновления
                        <select defaultValue={pdm.mode} name="mode">
                          <option value="MANUAL">Вручную</option>
                          <option value="A2">Опрос каждые 60 с</option>
                          <option value="A3">События и сверка каждые 300 с</option>
                        </select>
                      </label>
                      <button disabled={busy}>Сохранить отбор и режим</button>
                    </form>
                  </>
                )}
              </Panel>
              {pdm && (
                <Panel title="Обмен комплектами">
                  <p>Выгрузка читает данные PDM. Импорт использует только проверенный ZIP.</p>
                  <div className={s.buttons}>
                    <button
                      disabled={busy}
                      onClick={() =>
                        action(async () => {
                          const file = await api.post(url + '/export', {}, { responseType: 'blob' });
                          const el = document.createElement('a');
                          el.href = URL.createObjectURL(file.data);
                          el.download = 'snapshot.zip';
                          el.click();
                          setTimeout(() => URL.revokeObjectURL(el.href), 5000);
                        })
                      }
                    >
                      <Download size={16} />
                      Выгрузить ZIP
                    </button>
                    <label className={s.upload}>
                      <Upload size={16} />
                      Импорт ZIP
                      <input
                        hidden
                        type="file"
                        accept=".zip"
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          e.target.value = '';
                          if (!file) return;
                          const body = new FormData();
                          body.append('file', file);
                          void action(async () => {
                            await api.post(url + '/packages', body);
                            go(2);
                          }, 'Комплект принят в обработку.');
                        }}
                      />
                    </label>
                  </div>
                </Panel>
              )}
            </div>
            <div className={s.stack}>
              {rules && (
                <Panel title={'Соответствие полей · версия ' + rules.version}>
                  <p>Сохранение создаёт новую версию правил для следующих заданий.</p>
                  {rules.rules.map((r) => (
                    <details key={r.name + rules.version}>
                      <summary>
                        {r.name} · {r.field} {r.rawUnit}
                      </summary>
                      <form
                        className={s.form}
                        onSubmit={(e) => {
                          const b = form(e);
                          void action(
                            () => api.put(url + '/profile', { ...b, name: r.name }),
                            'Профиль сохранён.',
                          );
                        }}
                      >
                        <label>
                          Поле PDM
                          <input name="field" defaultValue={r.field} required />
                        </label>
                        <label>
                          Единица
                          <input name="rawUnit" defaultValue={r.rawUnit} />
                        </label>
                        <button disabled={busy}>Сохранить правило</button>
                      </form>
                    </details>
                  ))}
                </Panel>
              )}
              <Panel title="ERPNext">
                {erp ? (
                  <p>{erp.externalSpace} · Подключено</p>
                ) : (
                  <p>
                    Дополнительно для цены, склада и заявок. Коды номенклатуры привязываются в разделе
                    «Изделия».
                  </p>
                )}
                <details>
                  <summary>Настроить ERPNext</summary>
                  <form
                    className={s.form}
                    onSubmit={(e) => {
                      const b = form(e);
                      void action(() => api.post(url + '/erp', b), 'Доступ к цене и складу подтверждён.');
                    }}
                  >
                    {Object.entries({
                      company: 'Компания',
                      customer: 'Контрагент',
                      priceList: 'Прайс-лист',
                      warehouse: 'Склад',
                      code: 'Контрольная позиция',
                      token: 'Ключ и секрет API',
                    }).map(([k, v]) => (
                      <label key={k}>
                        {v}
                        <input type={k === 'token' ? 'password' : 'text'} name={k} required />
                      </label>
                    ))}
                    <button disabled={busy}>Подключить ERPNext</button>
                  </form>
                </details>
              </Panel>
            </div>
          </div>
        )}
        {data && tab === 2 && (
          <Panel title="Журнал обновлений">
            <p>
              Последняя полная сверка · {when(pdm?.lastCheck)}　Следующая проверка ·{' '}
              {when(pdm?.nextCheck)}
            </p>
            {!data.runs.length && <p>Получение ещё не запускалось.</p>}
            {data.runs.map((r) => (
              <div key={r.id} className={s.run}>
                <div className={s.row}>
                  <div>
                    <b>
                      № {r.id} · {labels[r.mode]}
                    </b>
                    <small>
                      {when(r.createdAt)} · {r.requests} запросов · {(r.bytes / 1024).toFixed(1)} КБ
                    </small>
                  </div>
                  <Status value={r.state} />
                </div>
                {r.state === 'RUNNING' && <p>{labels[r.stage] || r.stage}</p>}
                {r.problem && (
                  <div className={s.error}>
                    {r.problem.product} · {labels[r.problem.stage] || r.problem.stage}. {r.problem.reason}{' '}
                    {r.problem.fix}
                  </div>
                )}
                {r.result.map((v) => (
                  <button
                    key={v.code}
                    onClick={() => {
                      select(data.products.find((x) => x.code === v.code)?.id);
                      view(undefined);
                      go(0);
                    }}
                  >
                    {v.code} · {v.version} ·{' '}
                    {v.duplicate ? 'Без изменений' : v.reused ? 'GLB сохранён' : 'GLB подготовлен'}{' '}
                    <ChevronRight size={14} />
                  </button>
                ))}
              </div>
            ))}
          </Panel>
        )}
        {data && tab === 3 && (
          <Panel title="Состав открытого каталога">
            <p>
              Подтверждение меняет данные во всех связанных блоках. Макет страницы публикуется отдельно из
              редактора.
            </p>
            {data.products.map((p) => (
              <div className={s.file} key={p.id}>
                <Box size={16} />
                <b>{p.code}</b>
                <span>
                  {p.revisions.find((r) => r.state === 'PUBLISHED')?.version || 'Нет публикации'}
                </span>
                <button
                  onClick={() => {
                    select(p.id);
                    view(undefined);
                    go(0);
                  }}
                >
                  Редакции <ChevronRight size={15} />
                </button>
              </div>
            ))}
            <Link className={s.back} href={'/sites/settings/' + id}>
              Открыть страницы сайта <ArrowRight size={15} />
            </Link>
          </Panel>
        )}
      </div>
    </main>
  );
}
