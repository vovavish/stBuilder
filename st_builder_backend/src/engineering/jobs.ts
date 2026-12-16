import { Injectable, OnModuleDestroy, OnModuleInit } from '@nestjs/common';
import { EngineeringSource, IntegrationRun, Prisma } from '@prisma/client';
import { PrismaService } from '../prisma/prisma.service';
import { Issue, check, json, keyOK, validate, zero } from './contracts';
import { Credentials, DocDoku, Sources } from './sources';
import { Revisions, Progress } from './revisions';
import { Packages } from './packages';

type Input = {
  code?: string;
  release?: string;
  key?: string;
  size?: number;
  trigger?: string;
  selection?: string[];
  profile?: number;
};
const delay = (mode: string) => (mode === 'A2' ? 60000 : 300000);
const lease = () => new Date(Date.now() + 180000);

@Injectable()
export class Jobs implements OnModuleInit, OnModuleDestroy {
  private timer?: NodeJS.Timeout;
  private busy = false;
  private nextSweep = 0;
  constructor(
    private db: PrismaService,
    private sources: Sources,
    private revisions: Revisions,
    private packages: Packages,
  ) {}
  onModuleInit() {
    this.timer = setInterval(
      () => this.work().catch(() => console.error('Очередь интеграции временно недоступна.')),
      600,
    );
    this.timer.unref();
  }
  onModuleDestroy() {
    clearInterval(this.timer);
  }
  async enqueue(src: EngineeringSource, mode: string, input: Input, eventKey?: string) {
    const mapping = await this.db.mappingProfile.findFirstOrThrow({
      where: { sourceId: src.id },
      orderBy: { version: 'desc' },
    });
    const request = json({ ...input, selection: src.selection, profile: mapping.id });
    const data = { sourceId: src.id, mode, request };
    if (!eventKey) return this.db.integrationRun.create({ data, select: { id: true, state: true } });
    const where = { sourceId_eventKey: { sourceId: src.id, eventKey } };
    try {
      const item = await this.db.integrationEvent.create({
        data: { sourceId: src.id, eventKey, job: { create: data } },
        include: { job: true },
      });
      return { id: item.job!.id, state: item.job!.state, duplicate: false };
    } catch (err) {
      if (!(err instanceof Prisma.PrismaClientKnownRequestError && err.code === 'P2002')) throw err;
      const item = await this.db.integrationEvent.findUniqueOrThrow({ where, include: { job: true } });
      return { id: item.job!.id, state: item.job!.state, duplicate: true };
    }
  }
  async scan() {
    const due = await this.db.engineeringSource.findMany({
      where: { kind: 'PDM', mode: { in: ['A2', 'A3'] }, nextCheck: { lte: new Date() } },
    });
    for (const src of due) {
      await this.db.$transaction(async (tx) => {
        const claimed = await tx.engineeringSource.updateMany({
          where: { id: src.id, nextCheck: src.nextCheck, mode: src.mode },
          data: { nextCheck: new Date(Date.now() + delay(src.mode)) },
        });
        if (!claimed.count) return;
        const profile = await tx.mappingProfile.findFirstOrThrow({
          where: { sourceId: src.id },
          orderBy: { version: 'desc' },
        });
        const request = json({
          trigger: src.mode === 'A3' ? 'reconcile' : 'poll',
          selection: src.selection,
          profile: profile.id,
        });
        await tx.integrationRun.create({ data: { sourceId: src.id, mode: src.mode, request } });
      });
    }
  }
  private async work() {
    if (this.busy) return;
    this.busy = true;
    try {
      if (Date.now() >= this.nextSweep) {
        this.nextSweep = Date.now() + 2500;
        await this.scan();
      }
      const filter = { OR: [{ state: 'QUEUED' }, { state: 'RUNNING', leaseUntil: { lt: new Date() } }] };
      const task = await this.db.integrationRun.findFirst({
        where: filter,
        orderBy: { id: 'asc' },
        include: { source: true },
      });
      if (!task) return;
      const claim = await this.db.integrationRun.updateMany({
        where: { id: task.id, ...filter, attempts: task.attempts },
        data: {
          state: 'RUNNING',
          startedAt: new Date(),
          leaseUntil: lease(),
          attempts: { increment: 1 },
        },
      });
      if (claim.count) await this.execute(task, task.source);
    } finally {
      this.busy = false;
    }
  }
  async pdm(src: EngineeringSource, meter = zero()) {
    return new DocDoku(await this.sources.read<Credentials>(src), meter).login();
  }
  async execute(job: IntegrationRun, src: EngineeringSource) {
    const input = job.request as Input;
    const trace: Record<string, unknown>[] = (job.trace as Record<string, unknown>[]) || [];
    const meter = zero(),
      result = [];
    let lastFlush = 0;
    const started = performance.now(),
      attempt = job.attempts + 1;
    let stage = 'START',
      code = input.code || '',
      release = input.release || '';
    const where = { id: job.id, attempts: attempt };
    const tick: Progress = async (name, info = {}) => {
      stage = name;
      trace.push({
        stage,
        code,
        release,
        ...info,
        attempt,
        at: new Date(),
        elapsedMs: Math.round(performance.now() - started),
        ...meter,
      });
      // Keep every observation, but checkpoint large traces in batches. Rewriting a
      // growing JSON document at every transition made the write volume quadratic.
      const now = performance.now();
      if (trace.length <= 12 || name === 'READY' || now - lastFlush >= 15000) {
        await this.db.integrationRun.update({
          where,
          data: { stage, trace: json(trace), leaseUntil: lease(), ...meter },
        });
        lastFlush = now;
      }
    };
    try {
      const profile = await this.db.mappingProfile.findFirstOrThrow({
        where: { id: input.profile, sourceId: src.id },
        orderBy: { version: 'desc' },
      });
      if (job.mode === 'A1') {
        meter.bytes = input.size || 0;
        await tick('PACKAGE');
        const records = await this.packages.load(input.key!);
        for (const r of records) {
          code = keyOK(r.code) ? r.code : '';
          release = keyOK(r.release) ? r.release : '';
          validate(r, src.externalSpace);
        }
        for (const r of records) {
          code = r.code;
          release = r.release;
          result.push(await this.revisions.ingest(src, profile, r, tick));
        }
      } else {
        await tick('AUTH');
        const pdm = await this.pdm(src, meter);
        await tick('DISCOVER');
        const selection = input.selection || [];
        const targets =
          input.release && input.code
            ? [{ number: input.code, version: input.release }]
            : await pdm.latest(input.code ? [input.code] : selection);
        check(
          targets.length,
          'EMPTY',
          'Нет доступных выпущенных изделий.',
          'Проверьте отбор и статус выпуска в PDM.',
        );
        for (const item of targets) {
          code = item.number;
          release = item.version;
          check(keyOK(code) && keyOK(release), 'KEY', 'Нет номера изделия или выпуска.');
          await tick('FETCH');
          const record = await pdm.read(code, release);
          await tick('FILES_COMPLETE', { iteration: record.iteration });
          result.push(await this.revisions.ingest(src, profile, record, tick));
        }
        if (!input.code)
          await this.db.engineeringSource.update({
            where: { id: src.id },
            data: { lastCheck: new Date() },
          });
      }
      await tick('READY');
      await this.db.integrationRun.update({
        where,
        data: {
          state: 'DONE',
          result: json(result),
          problem: Prisma.DbNull,
          leaseUntil: null,
          finishedAt: new Date(),
        },
      });
    } catch (e) {
      const problem =
        e instanceof Issue
          ? e
          : new Issue(
              'STORAGE',
              'Не удалось записать данные или прочитать файл.',
              'Проверьте хранилище и повторите задание.',
            );
      const retry =
        attempt < 3 && ['CONNECTION', 'HTTP_503', 'HTTP_502', 'CHANGED'].includes(problem.code);
      trace.push({ stage, code, release, attempt, at: new Date(), error: problem.code, ...meter });
      await this.db.integrationRun.updateMany({
        where,
        data: {
          state: retry ? 'QUEUED' : 'FAILED',
          stage,
          leaseUntil: null,
          finishedAt: retry ? null : new Date(),
          trace: json(trace),
          result: json(result),
          ...meter,
          problem: json({
            code: problem.code,
            product: code,
            release,
            stage,
            reason: problem.reason,
            fix: problem.fix,
          }),
        },
      });
    }
  }
}
