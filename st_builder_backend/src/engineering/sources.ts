import { Injectable } from '@nestjs/common';
import { EngineeringSource } from '@prisma/client';
import { join } from 'node:path';
import { randomUUID } from 'node:crypto';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { check, defaults, hash, Issue, json, keyOK, Meter, Rule, zero } from './contracts';
import { EngineeringStore } from './storage';
import { PrismaService } from '../prisma/prisma.service';

export type Credentials = { space: string; login: string; password: string; eventToken: string };
export type ERPConfig = {
  token: string;
  customer: string;
  company: string;
  warehouse: string;
  priceList: string;
};
export const fetchLocal = async (url: string, options: RequestInit = {}, ms = 15000) => {
  try {
    const response = await fetch(url, { ...options, redirect: 'error', signal: AbortSignal.timeout(ms) });
    if (!response.ok)
      throw new Issue(
        'HTTP_' + response.status,
        'Источник отклонил запрос (HTTP ' + response.status + ').',
        'Проверьте доступ, номер выпуска и наличие записи.',
      );
    return response;
  } catch (e) {
    if (e instanceof Issue) throw e;
    throw new Issue(
      'CONNECTION',
      'Источник недоступен.',
      'Проверьте состояние сервера и повторите получение.',
    );
  }
};

@Injectable()
export class Sources {
  constructor(
    private db: PrismaService,
    private store: EngineeringStore,
  ) {}
  async read<T>(source: EngineeringSource): Promise<T> {
    const path = join(this.store.root, 'credentials', source.credentialRef);
    check(/^[a-f0-9-]{36}$/.test(source.credentialRef), 'CONFIG', 'Не задан профиль доступа.');
    const config = JSON.parse(await readFile(path, 'utf8').catch(() => 'null'));
    check(config, 'CONFIG', 'Служебный профиль недоступен.', 'Подключите источник заново.');
    return config;
  }
  async connect(
    siteId: number,
    ownerId: number,
    kind: 'PDM' | 'ERP',
    space: string,
    credentials: Credentials | ERPConfig,
  ) {
    const workspace = await this.db.workspace.upsert({
      where: { ownerId },
      update: {},
      create: { ownerId },
    });
    const catalog = await this.db.siteCatalog.upsert({
      where: { siteId },
      update: {},
      create: { workspaceId: workspace.id, siteId },
    });
    check(catalog.workspaceId === workspace.id, 'OWNER', 'Нет доступа к рабочей области.');
    const existing = await this.get(siteId, kind);
    check(
      !existing || existing.externalSpace === space,
      'SPACE',
      'К сайту уже привязано другое пространство.',
      'Используйте отдельный сайт для нового источника.',
    );
    const credentialRef = randomUUID();
    const folder = join(this.store.root, 'credentials');
    await mkdir(folder, { recursive: true, mode: 0o700 });
    await writeFile(join(folder, credentialRef), JSON.stringify(credentials), {
      flag: 'wx',
      mode: 0o600,
    });
    if (existing)
      return this.db.engineeringSource.update({ where: { id: existing.id }, data: { credentialRef } });
    return this.db.engineeringSource.create({
      data: {
        siteId,
        credentialRef,
        externalSpace: space,
        kind,
        selection: [],
        ...(kind === 'PDM' ? { mappings: { create: { version: 1, rules: json(defaults) } } } : {}),
      },
    });
  }
  get(siteId: number, kind = 'PDM') {
    return this.db.engineeringSource.findUnique({ where: { siteId_kind: { siteId, kind } } });
  }
  async require(siteId: number, kind = 'PDM') {
    const source = await this.get(siteId, kind);
    check(source, 'SOURCE', 'Нет подключения ' + kind + '.', 'Откройте раздел «Подключения».');
    return source;
  }
  async mapping(sourceId: number, rule: Rule) {
    check(
      rule &&
        keyOK(rule.field) &&
        typeof rule.rawUnit === 'string' &&
        /^[а-яёА-ЯЁa-zA-Z0-9³/²]{0,16}$/.test(rule.rawUnit) &&
        defaults.some((r) => r.name === rule.name),
      'MAPPING',
      'Неизвестное поле или единица.',
    );
    const last = await this.db.mappingProfile.findFirstOrThrow({
      where: { sourceId },
      orderBy: { version: 'desc' },
    });
    const rules = (last.rules as unknown as Rule[]).map((r) =>
      r.name === rule.name ? { ...r, field: rule.field, rawUnit: rule.rawUnit } : r,
    );
    if (hash(JSON.stringify(json(rules))) === hash(JSON.stringify(last.rules))) return last;
    return this.db.mappingProfile.create({
      data: { sourceId, version: last.version + 1, rules: json(rules) },
    });
  }
}

type PdmHead = {
  number: string;
  name: string;
  version: string;
  status: string;
  releaseDate: string | number;
};
type Part = PdmHead & {
  workspaceId: string;
  partIterations: {
    workspaceId: string;
    number: string;
    version: string;
    iteration: number;
    instanceAttributes: { name: string; value: string }[];
    attachedFiles: { name: string; fullName: string }[];
  }[];
};

export class DocDoku {
  jwt = '';
  base = process.env.DOC_DOKU_API || 'http://127.0.0.1:18001/docdoku-plm-server-rest/api';
  constructor(
    private cred: Credentials,
    public meter: Meter = zero(),
  ) {}
  get prefix() {
    return '/workspaces/' + this.cred.space;
  }
  async get(path: string, binary = false) {
    this.meter.requests++;
    const res = await fetchLocal(this.base + path, { headers: { Authorization: 'Bearer ' + this.jwt } });
    if (Number(res.headers.get('content-length')) > 32 * 1024 ** 2)
      throw new Issue('SIZE', 'Слишком большой файл.', 'Проверьте размер вложения.');
    const chunks: Buffer[] = [];
    let size = 0;
    for await (const buf of res.body as unknown as AsyncIterable<Uint8Array>) {
      size += buf.byteLength;
      check(size <= 32 * 1024 ** 2, 'SIZE', 'Превышен размер ответа.');
      chunks.push(Buffer.from(buf));
    }
    this.meter.bytes += size;
    const data = Buffer.concat(chunks);
    return binary ? data : JSON.parse(data.toString());
  }
  async login() {
    const { login, password, space } = this.cred;
    check(
      keyOK(space) && typeof login === 'string' && typeof password === 'string' && !!password && !!login,
      'LOGIN',
      'Укажите рабочую область и служебную учётную запись.',
    );
    this.meter.requests++;
    const resp = await fetchLocal(this.base + '/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ login, password }),
    });
    this.jwt = resp.headers.get('jwt') || '';
    this.meter.bytes += (await resp.arrayBuffer()).byteLength;
    check(
      this.jwt && (await this.get(this.prefix + '/memberships/users/me')).readOnly === true,
      'ACCESS',
      'Нужен служебный доступ только на чтение.',
      'Укажите пользователя READ_ONLY данной области.',
    );
    return this;
  }
  async list() {
    // 2.6.2 ignores offset/limit on this route. Page the stable, complete index here.
    const page = (await this.get(this.prefix + '/parts')) as PdmHead[];
    check(Array.isArray(page), 'FORMAT', 'Неизвестный ответ списка PDM.');
    return page
      .filter((h) => keyOK(h.number) && keyOK(h.version))
      .map(({ number, name, version, status, releaseDate }) => ({
        number,
        name,
        version,
        status,
        releaseDate,
      }))
      .sort((a, b) => a.number.localeCompare(b.number) || a.version.localeCompare(b.version));
  }
  async latest(selection: string[]) {
    const index = await this.list();
    return releasedHeads(index, selection);
  }
  async read(code: string, release: string) {
    const space = this.cred.space;
    check(keyOK(code) && keyOK(release), 'KEY', 'Некорректный ключ изделия.');
    const path = this.prefix + '/parts/' + code + '-' + release;
    const part = (await this.get(path)) as Part;
    check(
      part.workspaceId === space &&
        part.number === code &&
        part.version === release &&
        part.status === 'RELEASED',
      'STATUS',
      'Редакция ' + code + ' ' + release + ' не выпущена.',
      'Выберите разрешённый выпуск RELEASED.',
    );
    const it = part.partIterations.slice().sort((a, b) => b.iteration - a.iteration)[0];
    check(
      it &&
        it.workspaceId === space &&
        it.number === code &&
        it.version === release &&
        Number.isSafeInteger(it.iteration),
      'ITERATION',
      'Не определена итерация.',
    );
    const fields: Record<string, string> = Object.fromEntries(
      it.instanceAttributes.map((a) => [a.name, String(a.value)]),
    );
    const names = {
      step: code + '.step',
      drawing: code + '.dxf',
      passport: fields.passport_file,
      image: code + '.png',
    };
    const files = [];
    for (const role of ['step', 'drawing', 'passport', 'image'] as const) {
      const name = names[role];
      // DocDoku can expose an inherited file and a replacement with the same name.
      // Only a path explicitly mapped by this iteration can disambiguate them.
      const selected = fields[role + '_path'];
      const matches = it.attachedFiles.filter(
        (f) => f.name === name && (selected === undefined || f.fullName === selected),
      );
      if (role === 'image' && selected === undefined && !matches.length) continue;
      check(
        matches.length === 1 && /^[\w-]+\.(step|dxf|pdf|png)$/.test(name),
        'ROLE',
        'Не определено вложение ' + role + '.',
      );
      const origin = matches[0].fullName;
      const prefix = [space, 'parts', code, release, it.iteration].join('/') + '/';
      check(
        origin === prefix + name || origin === prefix + 'attachedfiles/' + name,
        'PATH',
        'Вложение принадлежит другой итерации.',
      );
      const data: Buffer = await this.get('/files/' + origin, true);
      files.push({ role, name, origin, data, sha256: hash(data) });
    }
    const after = (await this.get(path)) as Part;
    check(
      after.status === 'RELEASED' &&
        JSON.stringify(after.partIterations) === JSON.stringify(part.partIterations),
      'CHANGED',
      'Состав изменился во время получения.',
      'Повторите чтение выпуска.',
    );
    return {
      space,
      code,
      title: part.name,
      release,
      iteration: it.iteration,
      status: part.status,
      fields,
      files,
    };
  }
}

export function releasedHeads(index: PdmHead[], selection: string[], pageSize = 50) {
  const latest = new Map<string, PdmHead>();
  for (let i = 0; i < index.length; i += pageSize) {
    for (const entry of index.slice(i, i + pageSize)) {
      if (entry.status !== 'RELEASED' || (selection.length && !selection.includes(entry.number)))
        continue;
      const previous = latest.get(entry.number);
      const time = new Date(entry.releaseDate).getTime();
      check(Number.isFinite(time), 'RELEASE_DATE', 'Отсутствует дата выпуска.');
      if (
        previous &&
        time === new Date(previous.releaseDate).getTime() &&
        previous.version !== entry.version
      )
        throw new Issue('AMBIGUOUS', 'Неоднозначен последний выпуск.', 'Укажите выпуск вручную.');
      if (!previous || time > new Date(previous.releaseDate).getTime()) latest.set(entry.number, entry);
    }
  }
  for (const code of selection)
    check(
      latest.has(code),
      'MISSING',
      'Не найден разрешённый выпуск ' + code + '.',
      'Проверьте статус в PDM.',
    );
  return [...latest.values()];
}
