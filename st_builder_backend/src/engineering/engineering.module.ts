import {
  ArgumentsHost,
  Body,
  Catch,
  Controller,
  ExceptionFilter,
  Get,
  Headers,
  HttpCode,
  Module,
  NotFoundException,
  Param,
  ParseIntPipe,
  Post,
  Put,
  Res,
  UploadedFile,
  UseFilters,
  UseInterceptors,
} from '@nestjs/common';
import { FileInterceptor } from '@nestjs/platform-express';
import { randomBytes, timingSafeEqual } from 'node:crypto';
import { Response } from 'express';
import { GetCurrentUserId, Public } from '../common/decorators';
import { PrismaService } from '../prisma/prisma.service';
import { check, Issue, keyOK, Rule, hash } from './contracts';
import { Sources, DocDoku, Credentials, ERPConfig } from './sources';
import { Jobs } from './jobs';
import { Packages } from './packages';
import { EngineeringStore } from './storage';
import { Revisions } from './revisions';
import { Commerce, ERPNext } from './commerce';

@Catch(Issue)
class IntegrationErrors implements ExceptionFilter {
  catch(problem: Issue, host: ArgumentsHost) {
    host
      .switchToHttp()
      .getResponse<Response>()
      .status(422)
      .json({ code: problem.code, message: problem.reason, fix: problem.fix });
  }
}

@Controller('engineering')
@UseFilters(IntegrationErrors)
class EngineeringController {
  constructor(
    private db: PrismaService,
    private sources: Sources,
    private jobs: Jobs,
    private store: EngineeringStore,
    private packages: Packages,
    private revisions: Revisions,
    private commerce: Commerce,
  ) {}
  async own(siteId: number, user_id: number) {
    const site = await this.db.usersSites.findUnique({ where: { id: siteId, user_id } });
    if (!site) throw new NotFoundException('Нет доступа к сайту.');
    return site;
  }
  @Get('sites/:site')
  async dashboard(@GetCurrentUserId() uid: number, @Param('site', ParseIntPipe) siteId: number) {
    const site = await this.own(siteId, uid);
    const [sources, products, runs] = await Promise.all([
      this.db.engineeringSource.findMany({
        where: { siteId },
        select: {
          kind: true,
          id: true,
          externalSpace: true,
          mode: true,
          selection: true,
          nextCheck: true,
          lastCheck: true,
          mappings: { orderBy: { version: 'desc' }, take: 1, select: { version: true, rules: true } },
        },
      }),
      this.revisions.list(siteId),
      this.db.integrationRun.findMany({
        where: { source: { siteId } },
        orderBy: { id: 'desc' },
        take: 12,
        select: {
          id: true,
          state: true,
          mode: true,
          stage: true,
          createdAt: true,
          finishedAt: true,
          problem: true,
          result: true,
          bytes: true,
          requests: true,
        },
      }),
    ]);
    return { site: site.site_name, slug: site.site_address, sources, products, runs };
  }
  @Post('sites/:site/pdm')
  async connect(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Body() b: Credentials,
  ) {
    await this.own(id, uid);
    const creds = {
      space: b.space,
      login: b.login,
      password: b.password,
      eventToken: randomBytes(32).toString('hex'),
    };
    const client = await new DocDoku(creds).login();
    const items = await client.list();
    const src = await this.sources.connect(id, uid, 'PDM', b.space, creds);
    return { id: src.id, items };
  }
  @Get('sites/:site/items')
  async items(@GetCurrentUserId() uid: number, @Param('site', ParseIntPipe) id: number) {
    await this.own(id, uid);
    return (await this.jobs.pdm(await this.sources.require(id))).list();
  }
  @Put('sites/:site/profile')
  async profile(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Body() rule: Rule,
  ) {
    await this.own(id, uid);
    return this.sources.mapping((await this.sources.require(id)).id, rule);
  }
  @Put('sites/:site/schedule')
  async schedule(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Body() b: { mode: string; selection: string[] },
  ) {
    await this.own(id, uid);
    const source = await this.sources.require(id);
    check(
      ['MANUAL', 'A2', 'A3'].includes(b.mode) &&
        Array.isArray(b.selection) &&
        b.selection.every(keyOK) &&
        b.selection.length <= 1000,
      'INPUT',
      'Проверьте режим и список обозначений.',
    );
    return this.db.engineeringSource.update({
      where: { id: source.id },
      data: {
        mode: b.mode,
        selection: [...new Set(b.selection)],
        nextCheck: b.mode === 'MANUAL' ? null : new Date(),
      },
      select: { id: true, mode: true, nextCheck: true, selection: true },
    });
  }
  @Post('sites/:site/runs')
  @HttpCode(202)
  async run(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Body() b: { code?: string; release?: string },
  ) {
    await this.own(id, uid);
    const s = await this.sources.require(id);
    check(
      (!b.code || keyOK(b.code)) && (!b.release || (b.code && keyOK(b.release))),
      'INPUT',
      'Укажите изделие и выпуск.',
    );
    return this.jobs.enqueue(s, s.mode === 'A3' && !b.release ? 'A3' : 'A2', {
      code: b.code,
      release: b.release,
      trigger: b.release ? 'manual' : 'reconcile',
    });
  }
  @Get('sites/:site/runs/:run')
  async job(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Param('run', ParseIntPipe) runId: number,
  ) {
    await this.own(id, uid);
    const job = await this.db.integrationRun.findFirst({ where: { id: runId, source: { siteId: id } } });
    if (!job) throw new NotFoundException();
    return job;
  }
  @Post('sites/:site/packages')
  @HttpCode(202)
  @UseInterceptors(
    FileInterceptor('file', { limits: { fileSize: 32 * 1024 * 1024, files: 1, fields: 0 } }),
  )
  async upload(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @UploadedFile() file: Express.Multer.File,
  ) {
    await this.own(id, uid);
    const s = await this.sources.require(id);
    check(file?.buffer && file.buffer.toString('ascii', 0, 2) === 'PK', 'ZIP', 'Выберите ZIP с описью.');
    return this.jobs.enqueue(s, 'A1', {
      key: await this.store.save(file.buffer),
      size: file.size,
      trigger: 'upload',
    });
  }
  @Post('sites/:site/export')
  async zip(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Body() b: { code?: string; release?: string },
    @Res() res: Response,
  ) {
    await this.own(id, uid);
    const s = await this.sources.require(id);
    const pdm = await this.jobs.pdm(s);
    const items =
      b.code && b.release
        ? [{ number: b.code, version: b.release }]
        : await pdm.latest(b.code ? [b.code] : s.selection);
    check(items.length, 'EMPTY', 'Нет разрешённых выпусков.');
    const records = [];
    for (const item of items) records.push(await pdm.read(item.number, item.version));
    const data = await this.packages.export(records);
    res.set({
      'X-Source-Bytes': String(pdm.meter.bytes),
      'X-Source-Requests': String(pdm.meter.requests),
      'Cache-Control': 'no-store',
    });
    res.attachment('snapshot.zip').send(data);
  }
  @Post('sites/:site/revisions/:revision/:action')
  async decide(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Param('revision', ParseIntPipe) rev: number,
    @Param('action') action: string,
    @Body() body?: { expectedPublicationId?: number | null },
  ) {
    await this.own(id, uid);
    const expected = body?.expectedPublicationId;
    check(
      expected == null || (Number.isSafeInteger(expected) && expected > 0),
      'PUBLICATION',
      'Неверный номер публикации.',
    );
    return this.revisions.decide(id, uid, rev, action, expected);
  }
  @Public()
  @Post('events/:source')
  @HttpCode(202)
  async receive(
    @Param('source', ParseIntPipe) sourceId: number,
    @Headers('authorization') auth: string,
    @Body() b: { kind: string; workspace: string; part: string; revision: string; releaseDate: string },
  ) {
    const src = await this.db.engineeringSource.findFirst({
      where: { id: sourceId, kind: 'PDM', mode: 'A3' },
    });
    if (!src) throw new NotFoundException();
    const secret = (await this.sources.read<Credentials>(src)).eventToken;
    if (!auth || !timingSafeEqual(Buffer.from(hash(auth)), Buffer.from(hash('Bearer ' + secret))))
      throw new NotFoundException();
    check(
      b.kind === 'part.released' &&
        b.workspace === src.externalSpace &&
        keyOK(b.part) &&
        keyOK(b.revision) &&
        Number.isFinite(Date.parse(b.releaseDate)) &&
        (!src.selection.length || src.selection.includes(b.part)),
      'EVENT',
      'Неверное событие или изделие вне отбора.',
    );
    const eventKey = hash(
      JSON.stringify([b.kind, b.workspace, b.part, b.revision, new Date(b.releaseDate).toISOString()]),
    );
    return this.jobs.enqueue(src, 'A3', { code: b.part, trigger: 'event' }, eventKey);
  }
  @Post('sites/:site/erp')
  async erp(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Body() b: ERPConfig & { code: string },
  ) {
    await this.own(id, uid);
    const cred = {
      company: b.company,
      customer: b.customer,
      priceList: b.priceList,
      warehouse: b.warehouse,
      token: b.token,
    };
    check(
      Object.values(cred).every((v) => typeof v === 'string' && v.trim() && v.length <= 150) &&
        keyOK(b.code),
      'ERP',
      'Заполните параметры подключения ERP.',
    );
    const offer = await new ERPNext(cred).offer(b.code);
    const src = await this.sources.connect(id, uid, 'ERP', b.company, cred);
    return { id: src.id, offer };
  }
  @Post('sites/:site/products/:product/erp')
  async bind(
    @GetCurrentUserId() uid: number,
    @Param('site', ParseIntPipe) id: number,
    @Param('product', ParseIntPipe) product: number,
    @Body() b: { code: string },
  ) {
    await this.own(id, uid);
    return this.commerce.bind(id, product, b.code);
  }
  @Public()
  @Get('public/:slug/catalog')
  catalog(@Param('slug') slug: string) {
    return this.revisions.catalog(slug);
  }
  @Public()
  @Get('public/:slug/products/:id/quote')
  offer(@Param('slug') slug: string, @Param('id', ParseIntPipe) id: number) {
    return this.commerce.quote(slug, id);
  }
  @Public()
  @Post('public/:slug/products/:id/requests')
  order(
    @Param('slug') slug: string,
    @Param('id', ParseIntPipe) id: number,
    @Body() b: { key: string; contact: string; qty: number; price: number },
  ) {
    return this.commerce.order(slug, id, b);
  }
  @Public()
  @Get('public/:slug/files/:id/:role')
  async file(
    @Param('slug') slug: string,
    @Param('id', ParseIntPipe) id: number,
    @Param('role') role: string,
    @Res() res: Response,
  ) {
    const { item, data } = await this.revisions.file(slug, id, role);
    const mime: Record<string, string> = {
      model: 'model/gltf-binary',
      passport: 'application/pdf',
      drawing: 'application/dxf',
      image: 'image/png',
    };
    res
      .set({
        'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': 'inline; filename="' + item.name + '"',
        'Cache-Control': 'no-store',
        'Content-Type': mime[role],
      })
      .send(data);
  }
}
@Module({
  providers: [EngineeringStore, Sources, Revisions, Packages, Jobs, Commerce],
  controllers: [EngineeringController],
})
export class EngineeringModule {}
