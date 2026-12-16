import { Injectable } from '@nestjs/common';
import { mkdtemp, readFile, mkdir, rm, writeFile, rename } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { randomUUID } from 'node:crypto';
import { check, hash, Issue } from './contracts';
export const run = promisify(execFile);
export const minimalEnv = () => ({
  PATH: process.env.PATH,
  SystemRoot: process.env.SystemRoot,
  TMP: process.env.TMP,
  TEMP: process.env.TEMP,
  PYTHONIOENCODING: 'utf-8',
});
@Injectable()
export class EngineeringStore {
  root = resolve(process.env.ENGINEERING_STORE || '../.local/engineering');
  converter = resolve('../checks/step/convert.mjs');
  async profile() {
    return hash(
      Buffer.concat(
        await Promise.all(
          ['config.json', 'convert.mjs', 'package-lock.json'].map((n) =>
            readFile(resolve('../checks/step', n)),
          ),
        ),
      ),
    );
  }
  path(key: string) {
    if (!/^[a-f0-9]{64}$/.test(key)) throw new Error('Invalid digest');
    return join(this.root, 'objects', key);
  }
  async read(key: string) {
    const data = await readFile(this.path(key)).catch(() => null);
    check(
      data && hash(data) === key,
      'MISSING',
      'Проверка сохранённого файла не пройдена.',
      'Восстановите файл из источника и повторите получение.',
    );
    return data;
  }
  async save(data: Buffer) {
    const key = hash(data);
    await mkdir(join(this.root, 'objects'), { recursive: true, mode: 0o700 });
    const path = this.path(key);
    if (await this.read(key).catch(() => null)) return key;
    const tmp = path + '.' + randomUUID() + '.tmp';
    try {
      await writeFile(tmp, data, { flag: 'wx', mode: 0o600 });
      await rename(tmp, path);
      await this.read(key);
      return key;
    } finally {
      await rm(tmp, { force: true });
    }
  }
  async convert(input: Buffer, name: string) {
    const dir = await mkdtemp(join(this.root, 'step-'));
    const src = join(dir, name);
    try {
      await writeFile(src, input, { flag: 'wx' });
      const child = run(process.execPath, [this.converter, src, dir], {
        env: minimalEnv(),
        timeout: 90000,
        maxBuffer: 1024 * 1024,
        windowsHide: true,
      });
      const { stdout } = await child.catch(() => {
        throw new Issue(
          'STEP',
          'Не удалось построить GLB.',
          'Проверьте целостность STEP и повторите подготовку.',
        );
      });
      const info = JSON.parse(stdout.trim().split('\n').pop()!);
      const data = await readFile(join(dir, name.replace(/\.step$/, '.glb')));
      check(
        info.sha256 === hash(input) &&
          info.glbSha256 === hash(data) &&
          info.validation.numErrors === 0 &&
          data.toString('ascii', 0, 4) === 'glTF',
        'GLB',
        'Проверка представления GLB не пройдена.',
      );
      const gltf = JSON.parse(data.toString('utf8', 20, 20 + data.readUInt32LE(12)));
      const bounds = gltf.meshes.flatMap((m: { primitives: { attributes: { POSITION: number } }[] }) =>
        m.primitives.map((p) => gltf.accessors[p.attributes.POSITION]),
      );
      const dimensions = [0, 2, 1].map(
        (i) =>
          1000 *
          (Math.max(...bounds.map((b: { max: number[] }) => b.max[i])) -
            Math.min(...bounds.map((b: { min: number[] }) => b.min[i]))),
      );
      return {
        sha256: await this.save(data),
        bytes: data.length,
        metrics: { ...info, dimensions, pid: child.child.pid },
      };
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  }
}
