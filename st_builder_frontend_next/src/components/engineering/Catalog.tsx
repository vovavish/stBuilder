'use client';
import { FormEvent, useEffect, useState } from 'react';
import { ArrowLeft, ArrowUpRight, Box, FileText, ScanLine, Download } from 'lucide-react';
import { Drawing, Model } from './Viewers';
import s from './catalog.module.scss';

const api = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:3000';
type FileRef = { role: string; name: string; url: string };
type Card = {
  code: string;
  productId: number;
  title: string;
  version: string;
  revisionId: number;
  attributes: { name: string; value: string; unit: string }[];
  files: FileRef[];
};
type Quote = { state: string; price: number; currency: string; quantity: number; checkedAt: string };
const num = (value: number) => value.toLocaleString('ru-RU');
function Offer({ path }: { path: string }) {
  const [quote, set] = useState<Quote>();
  const [open, toggle] = useState(false);
  const [key, token] = useState('');
  const [state, feedback] = useState('');
  const [busy, lock] = useState(false);
  useEffect(() => {
    let active = true;
    fetch(path + '/quote', { cache: 'no-store' })
      .then((r) => r.json())
      .then((data) => {
        if (active) set(data);
      })
      .catch(() => {
        if (active) set({ state: 'UNCONFIRMED' } as Quote);
      });
    return () => {
      active = false;
    };
  }, [path]);
  if (!quote || quote.state === 'UNLINKED') return null;
  if (quote.state !== 'CONFIRMED')
    return <p className={s.note}>Цена и наличие не подтверждены. Технические документы доступны.</p>;
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const data = new FormData(e.currentTarget);
    lock(true);
    try {
      const r = await fetch(path + '/requests', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          key,
          qty: Number(data.get('qty')),
          contact: data.get('contact'),
          price: quote?.price,
        }),
      });
      const result = await r.json();
      if (!r.ok) {
        feedback(result.message || 'Повторите отправку.');
        return;
      }
      feedback('Заявка принята. Номер ' + result.order);
      toggle(false);
    } catch {
      feedback('Ответ не получен. Повторите отправку с теми же данными.');
    } finally {
      lock(false);
    }
  }
  return (
    <div className={s.offer}>
      <div>
        <b>
          {num(quote.price)} {quote.currency}
        </b>
        <span>
          На складе {num(quote.quantity)} шт. · {new Date(quote.checkedAt).toLocaleString('ru-RU')}
        </span>
      </div>
      {!open && !state.startsWith('Заявка принята') && (
        <button
          disabled={quote.quantity < 1}
          onClick={() => {
            token(crypto.randomUUID());
            toggle(true);
          }}
        >
          Оставить заявку
        </button>
      )}
      {open && (
        <form onSubmit={send}>
          <label>
            Электронная почта
            <input name="contact" required type="email" />
          </label>
          <label>
            Количество
            <input
              name="qty"
              type="number"
              defaultValue={1}
              min={1}
              max={Math.min(1000, quote.quantity)}
              required
            />
          </label>
          <button disabled={busy}>{busy ? 'Отправляем…' : 'Отправить заявку'}</button>
        </form>
      )}
      {state && <p role="status">{state}</p>}
    </div>
  );
}

function Detail({ card, path, back }: { card: Card; path: string; back?: () => void }) {
  const [view, select] = useState('model');
  const files = Object.fromEntries(card.files.map((f) => [f.role, api + f.url]));
  return (
    <div className={s.product}>
      {back && (
        <button className={s.back} onClick={back}>
          <ArrowLeft size={16} />
          Все изделия
        </button>
      )}
      <div className={s.heading}>
        <div>
          <span className={s.overline}>Техническая документация</span>
          <h2>{card.title}</h2>
        </div>
        <span className={s.chip}>Выпуск {card.version}</span>
      </div>
      <div className={s.body}>
        <div className={s.preview}>
          <div className={s.tabs}>
            {[
              { id: 'model', label: '3D-модель', icon: Box },
              { id: 'drawing', label: 'Чертёж DXF', icon: ScanLine },
              { id: 'passport', label: 'Паспорт PDF', icon: FileText },
            ].map((t) => (
              <button key={t.id} aria-pressed={view === t.id} onClick={() => select(t.id)}>
                <t.icon size={17} />
                {t.label}
              </button>
            ))}
          </div>
          {view === 'model' ? (
            <Model url={files.model} poster={files.image} />
          ) : view === 'drawing' ? (
            <Drawing url={files.drawing} />
          ) : (
            <iframe className={s.pdf} title="Паспорт изделия" src={files.passport} />
          )}
          <div className={s.links}>
            <span>
              {view === 'model' ? 'Вращение мышью · масштаб колесом' : card.code + ' · ' + card.version}
            </span>
            <a href={files[view]} rel="noreferrer" target="_blank">
              <Download size={15} />
              Открыть {view === 'model' ? 'GLB' : view === 'drawing' ? 'DXF' : 'PDF'}
            </a>
          </div>
        </div>
        <div className={s.details}>
          <h3>Характеристики</h3>
          <dl>
            {card.attributes.map((a) => (
              <div key={a.name}>
                <dt>{a.name}</dt>
                <dd>
                  {a.value.replace('.', ',')} {a.unit}
                </dd>
              </div>
            ))}
          </dl>
          <div className={s.downloads}>
            <a href={files.drawing} target="_blank" rel="noreferrer">
              <ScanLine size={16} />
              Чертёж DXF
            </a>
            <a href={files.passport} target="_blank" rel="noreferrer">
              <FileText size={16} />
              Паспорт PDF
            </a>
          </div>
          <Offer path={path + '/products/' + card.productId} />
        </div>
      </div>
    </div>
  );
}

export type BlockProps = { kind: 'catalog' | 'card'; productId?: number; slug?: string };
export function Catalog({ kind, productId, slug }: BlockProps) {
  const [items, set] = useState<Card[]>(),
    [error, fail] = useState(false);
  const [chosen, choose] = useState<number>();
  const path = api + '/engineering/public/' + encodeURIComponent(slug || '');
  useEffect(() => {
    if (!slug) return;
    let active = true;
    fail(false);
    fetch(path + '/catalog', { cache: 'no-store' })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((d) => {
        if (active) set(d.items);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [path, slug]);
  const card =
    kind === 'catalog'
      ? items?.find((p) => p.productId === chosen)
      : items?.find((p) => p.productId === productId);
  return (
    <section className={s.catalog} aria-label="Инженерный каталог">
      {error ? (
        <p>Не удалось загрузить каталог. Обновите страницу.</p>
      ) : !items ? (
        <p>Загружаем каталог…</p>
      ) : card ? (
        <Detail
          key={card.revisionId}
          path={path}
          card={card}
          back={kind === 'catalog' ? () => choose(undefined) : undefined}
        />
      ) : kind === 'card' || !items.length ? (
        <p>Нет опубликованных изделий.</p>
      ) : (
        <>
          <span className={s.overline}>Продукция предприятия</span>
          <h2>Каталог оборудования</h2>
          <div className={s.grid}>
            {items.map((p) => {
              const img = p.files.find((f) => f.role === 'image');
              return (
                <button className={s.tile} key={p.productId} onClick={() => choose(p.productId)}>
                  <span
                    className={s.picture}
                    style={img ? { backgroundImage: 'url(' + api + img.url + ')' } : {}}
                  >
                    <span>{p.version}</span>
                  </span>
                  <span className={s.caption}>
                    <b>{p.title}</b>
                    <ArrowUpRight size={21} />
                  </span>
                  <span className={s.spec}>
                    {p.attributes
                      .filter((x) => ['Подача', 'Мощность'].includes(x.name))
                      .map((a) => a.value.replace('.', ',') + ' ' + a.unit)
                      .join('   ·   ')}
                  </span>
                </button>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
