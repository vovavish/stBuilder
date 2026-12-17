import { createHash } from 'node:crypto';
import { Prisma } from '@prisma/client';

export const hash = (bytes: Buffer | string) => createHash('sha256').update(bytes).digest('hex');
export const json = (obj: unknown): Prisma.InputJsonValue => JSON.parse(JSON.stringify(obj));
export const keyOK = (s: unknown): s is string =>
  typeof s === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/.test(s);
export type FileRole = 'step' | 'drawing' | 'passport' | 'image';
export type Attachment = { role: FileRole; name: string; origin: string; data: Buffer; sha256: string };
export type Release = {
  space: string;
  code: string;
  title: string;
  release: string;
  iteration: number;
  status: string;
  fields: Record<string, string>;
  files: Attachment[];
};
export type Rule = { field: string; name: string; rawUnit: string; required?: boolean };
export const defaults: Rule[] = [
  { field: 'flow_m3_h', name: 'Подача', rawUnit: 'м³/ч' },
  { field: 'length_mm', name: 'Длина', rawUnit: 'мм' },
  { field: 'width_mm', name: 'Ширина', rawUnit: 'мм' },
  { field: 'height_mm', name: 'Высота', rawUnit: 'мм' },
  { field: 'mass_g', name: 'Масса', rawUnit: 'г', required: false },
  { field: 'power_kw', name: 'Мощность', rawUnit: 'кВт', required: false },
  { field: 'head_m', name: 'Напор', rawUnit: 'м', required: false },
  { field: 'material', name: 'Материал корпуса', rawUnit: '', required: false },
];
const conversions: Record<string, Record<string, number>> = {
  Подача: { 'м³/ч': 1, 'л/с': 3.6 },
  Масса: { кг: 1, г: 0.001 },
  Мощность: { кВт: 1, Вт: 0.001 },
  Напор: { м: 1, мм: 0.001 },
  'Материал корпуса': { '': 1 },
};
for (const name of ['Длина', 'Ширина', 'Высота']) conversions[name] = { мм: 1, м: 1000 };
export class Issue extends Error {
  constructor(
    public code: string,
    public reason: string,
    public fix: string,
  ) {
    super(code);
  }
}
export function check(
  ok: unknown,
  code: string,
  reason: string,
  fix = 'Проверьте состав и повторите получение.',
): asserts ok {
  if (!ok) throw new Issue(code, reason, fix);
}
export function normalize(fields: Record<string, string>, rules: Rule[]) {
  return rules.flatMap(({ field, name, rawUnit, required }) => {
    const rawValue = fields[field];
    if (rawValue == null && required === false) return [];
    const factor = conversions[name]?.[rawUnit];
    check(
      typeof factor === 'number',
      'UNIT',
      'Неизвестная единица «' + rawUnit + '» для ' + field,
      'Выберите единицу измерения в профиле полей.',
    );
    check(
      rawValue != null && String(rawValue).trim() && String(rawValue).length <= 120,
      'FIELD',
      'Не заполнено поле ' + field,
      'Исправьте соответствие полей или данные PDM.',
    );
    let value = String(rawValue).trim();
    if (rawUnit) {
      check(
        /^\d+([.]\d+)?$/.test(value) && Number.isFinite(+value) && +value > 0 && +value <= 1e10,
        'NUMBER',
        'Некорректное значение ' + field,
      );
      value = new Prisma.Decimal(value).mul(factor).toString();
    }
    return [
      {
        name,
        field,
        rawValue: String(rawValue),
        rawUnit,
        unit: Object.keys(conversions[name])[0],
        factor: String(factor),
        value,
      },
    ];
  });
}
export function validate(r: Release, space: string) {
  check(
    keyOK(r.code) &&
      keyOK(r.release) &&
      r.space === space &&
      r.status === 'RELEASED' &&
      Number.isSafeInteger(r.iteration) &&
      r.iteration > 0 &&
      typeof r.title === 'string' &&
      r.title.length <= 150,
    'STATUS',
    'Выпуск не разрешён или относится к другому источнику.',
    'Проверьте номер, рабочую область и статус RELEASED.',
  );
  const allowed: Record<FileRole, string> = {
    step: r.code + '.step',
    drawing: r.code + '.dxf',
    passport: r.fields.passport_file,
    image: r.code + '.png',
  };
  const base = [space, 'parts', r.code, r.release, r.iteration].join('/') + '/';
  for (const role of ['step', 'drawing', 'passport', 'image'] as const) {
    const matches = r.files.filter((x) => x.role === role);
    const selected = r.fields[role + '_path'];
    if (role === 'image' && selected === undefined && matches.length === 0) continue;
    check(matches.length === 1, 'ROLE', 'Отсутствует файл или повторена роль ' + role);
    const f = matches[0];
    check(
      f.name === allowed[role] &&
        /^[\w-]+\.(step|dxf|pdf|png)$/.test(f.name) &&
        (role !== 'passport' || f.name.endsWith('.pdf')) &&
        (selected === undefined || selected === f.origin) &&
        [base + f.name, base + 'attachedfiles/' + f.name].includes(f.origin),
      'ORIGIN',
      'Неверное имя или путь вложения ' + role,
    );
    check(
      f.data.length > 0 && f.data.length <= 32 * 1024 * 1024 && hash(f.data) === f.sha256,
      'CHECKSUM',
      'Размер или контрольная сумма не совпали для ' + f.name,
      'Сформируйте комплект заново из исходного выпуска.',
    );
    const head = f.data.subarray(0, 256).toString('latin1');
    const tail = f.data.subarray(-512).toString('latin1');
    if (role === 'passport')
      check(head.startsWith('%PDF-') && tail.includes('%%EOF'), 'PDF', 'Повреждён паспорт.');
    if (role === 'drawing')
      check(head.includes('SECTION') && tail.includes('EOF'), 'DXF', 'Повреждён чертёж.');
    if (role === 'image')
      check(
        f.data.subarray(0, 8).toString('hex') === '89504e470d0a1a0a',
        'PNG',
        'Повреждено изображение.',
      );
  }
  check(
    r.files.every((x) => Object.prototype.hasOwnProperty.call(allowed, x.role)),
    'ROLE',
    'Назначение файла не определено.',
  );
  return hash(
    JSON.stringify([
      r.space,
      r.code,
      r.title,
      r.release,
      r.iteration,
      Object.entries(r.fields).sort(),
      r.files.map((f) => [f.role, f.origin, f.sha256]).sort(),
    ]),
  );
}
export type Meter = { requests: number; bytes: number };
export const zero = (): Meter => ({ requests: 0, bytes: 0 });
