import { Injectable } from '@nestjs/common';
import { mkdtemp, mkdir, readFile, writeFile, rm } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { Release, Issue, Attachment } from './contracts';
import { EngineeringStore, run, minimalEnv } from './storage';

@Injectable()
export class Packages {
  constructor(private store: EngineeringStore) {}
  script = resolve('../checks/engineering/package_io.py');
  async invoke(...args: string[]) {
    try {
      return (
        await run(process.env.ENGINEERING_PYTHON || 'python', [this.script, ...args], {
          windowsHide: true,
          env: minimalEnv(),
          timeout: 60000,
          maxBuffer: 140 * 1024 ** 2,
        })
      ).stdout;
    } catch (e) {
      if (String(e?.stderr).includes('CHECKSUM'))
        throw new Issue(
          'CHECKSUM',
          'Контрольная сумма из описи не совпала.',
          'Выгрузите комплект заново и проверьте источник.',
        );
      throw new Issue(
        'PACKAGE',
        'Нарушена структура или целостность пакета.',
        'Проверьте CSV, относительные пути, размеры и роли файлов.',
      );
    }
  }
  async load(key: string): Promise<Release[]> {
    await this.store.read(key);
    const rows = JSON.parse(await this.invoke('decode', this.store.path(key)));
    return rows.map((r: Release) => ({
      ...r,
      files: r.files.map((f: Attachment) => ({ ...f, data: Buffer.from(String(f.data), 'base64') })),
    }));
  }
  async export(records: Release[]) {
    await mkdir(this.store.root, { recursive: true });
    const path = await mkdtemp(join(this.store.root, 'export-'));
    try {
      const payload = records.map((r) => ({
        ...r,
        files: r.files.map((f) => ({ ...f, data: f.data.toString('base64') })),
      }));
      await writeFile(join(path, 'data.json'), JSON.stringify(payload));
      await this.invoke('encode', join(path, 'data.json'), join(path, 'snapshot.zip'));
      return await readFile(join(path, 'snapshot.zip'));
    } finally {
      await rm(path, { recursive: true, force: true });
    }
  }
}
