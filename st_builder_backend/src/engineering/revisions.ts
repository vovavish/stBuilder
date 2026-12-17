import { Injectable, NotFoundException } from '@nestjs/common';
import { EngineeringSource, MappingProfile, Prisma } from '@prisma/client';
import { PrismaService } from '../prisma/prisma.service';
import { EngineeringStore } from './storage';
import { Issue, Release, Rule, check, hash, json, normalize, validate } from './contracts';

const detail = {
  snapshot: {
    include: { attributes: { orderBy: { id: 'asc' as const } }, profile: { select: { version: true } } },
  },
  members: { include: { asset: { include: { derived: true } } } },
} satisfies Prisma.ProductRevisionInclude;
type Detailed = Prisma.ProductRevisionGetPayload<{ include: typeof detail }>;
export type Progress = (stage: string, info?: Record<string, unknown>) => Promise<void>;

function manifest(r: Detailed) {
  const s = r.snapshot;
  const files = r.members.map(({ role, asset }) => {
    if (role === 'step') {
      const glb = asset.derived[0];
      check(glb, 'MISSING', 'Отсутствует модель GLB.');
      return {
        role: 'model',
        name: r.snapshot.externalKey + '.glb',
        sha256: glb.sha256,
        bytes: glb.bytes,
      };
    }
    return { role, name: asset.name, sha256: asset.sha256, bytes: asset.bytes };
  });
  for (const role of ['drawing', 'passport', 'model'])
    check(
      files.some((f) => f.role === role),
      'MISSING',
      'Неполный набор файлов.',
    );
  return {
    productId: r.productId,
    revisionId: r.id,
    code: s.externalKey,
    title: s.sourceName,
    version: s.release + '.' + s.iteration,
    attributes: s.attributes.map(({ name, value, unit }) => ({ name, value, unit })),
    files,
  };
}
export type Card = ReturnType<typeof manifest>;

@Injectable()
export class Revisions {
  constructor(
    private db: PrismaService,
    private store: EngineeringStore,
  ) {}
  async ingest(source: EngineeringSource, profile: MappingProfile, r: Release, tick: Progress) {
    await tick('VERIFY', { code: r.code, release: r.release, iteration: r.iteration });
    const fingerprint = validate(r, source.externalSpace);
    const attributes = normalize(r.fields, profile.rules as unknown as Rule[]);
    const conversion = await this.store.profile();
    const composition = hash([fingerprint, profile.version, conversion].join(':'));
    const match = await this.db.releaseSnapshot.findUnique({
      where: {
        profileId_externalKey_release_iteration: {
          profileId: profile.id,
          externalKey: r.code,
          release: r.release,
          iteration: r.iteration,
        },
      },
      include: { revision: true },
    });
    check(
      !match || match.fingerprint === fingerprint,
      'IMMUTABLE',
      'Содержимое уже прочитанного выпуска изменилось.',
      'Создайте новую итерацию в PDM.',
    );
    await tick('STORE');
    for (const f of r.files) await this.store.save(f.data);
    const step = r.files.find((f) => f.role === 'step')!;
    const cached = await this.db.derivedAsset.findFirst({
      where: {
        inputHash: step.sha256,
        profile: conversion,
        asset: { snapshot: { profile: { sourceId: source.id } } },
      },
    });
    const reuse =
      cached &&
      (await this.store.read(cached.sha256).then(
        () => true,
        () => false,
      ));
    await tick(reuse ? 'CACHE' : 'CONVERT', { input: step.sha256 });
    const glb = reuse ? cached! : await this.store.convert(step.data, step.name);
    const info = glb.metrics as { dimensions: number[]; pid: number };
    await tick('VALIDATE_GLB', {
      reused: !!reuse,
      sha256: glb.sha256,
      ...(reuse ? {} : { pid: info.pid }),
    });
    for (const [i, key] of ['Длина', 'Ширина', 'Высота'].entries()) {
      const dimension = attributes.find((x) => x.name === key);
      check(
        dimension && Math.abs(+dimension.value - info.dimensions[i]) <= 0.5,
        'DIMENSIONS',
        'Размер модели не совпал с полем «' + key + '».',
        'Сверьте единицы и габариты STEP.',
      );
    }
    if (match?.revision) {
      check(
        match.revision.composition === composition,
        'PROFILE',
        'Изменился профиль конвертации.',
        'Создайте новую версию правил.',
      );
      return {
        id: match.revision.id,
        code: r.code,
        version: r.release + '.' + r.iteration,
        composition,
        reused: !!reuse,
        duplicate: true,
      };
    }
    await tick('RECORD');
    const revision = await this.db.$transaction(async (tx) => {
      const externalKey = r.code,
        sourceId = source.id;
      const binding = await tx.externalBinding.findUnique({
        where: { sourceId_externalKey: { sourceId, externalKey } },
      });
      const productId =
        binding?.productId ??
        (
          await tx.product.create({
            data: {
              siteId: source.siteId,
              code: r.code,
              bindings: { create: { sourceId, externalKey } },
            },
          })
        ).id;
      const snapshot = await tx.releaseSnapshot.create({
        data: {
          profileId: profile.id,
          externalKey,
          release: r.release,
          iteration: r.iteration,
          fingerprint,
          sourceName: r.title,
          attributes: { create: attributes },
          files: {
            create: r.files.map((f) => ({
              role: f.role,
              name: f.name,
              origin: f.origin,
              bytes: f.data.byteLength,
              sha256: f.sha256,
              ...(f.role === 'step'
                ? {
                    derived: {
                      create: {
                        profile: conversion,
                        inputHash: step.sha256,
                        sha256: glb.sha256,
                        bytes: glb.bytes,
                        metrics: json(glb.metrics),
                      },
                    },
                  }
                : {}),
            })),
          },
        },
        include: { files: true },
      });
      return tx.productRevision.create({
        data: {
          snapshotId: snapshot.id,
          productId,
          composition,
          members: { create: snapshot.files.map((a) => ({ assetId: a.id, role: a.role })) },
        },
      });
    });
    return {
      id: revision.id,
      code: r.code,
      version: r.release + '.' + r.iteration,
      composition,
      reused: !!reuse,
      duplicate: false,
    };
  }
  async list(siteId: number) {
    const products = await this.db.product.findMany({
      where: { siteId },
      orderBy: { code: 'asc' },
      include: {
        revisions: { include: detail, orderBy: { id: 'desc' } },
        publications: { where: { supersededAt: null }, select: { id: true, revisionId: true } },
        bindings: { include: { source: { select: { kind: true } } } },
      },
    });
    return products.map((p) => {
      const published = p.revisions.find((r) => r.state === 'PUBLISHED');
      const current = published && manifest(published);
      const publication = p.publications[0];
      check(
        p.publications.length <= 1 && publication?.revisionId === published?.id,
        'REFRESH',
        'Во время чтения публикация изменилась.',
        'Обновите список редакций.',
      );
      return {
        id: p.id,
        publicationId: publication?.id ?? null,
        code: p.code,
        erp: p.bindings.find((b) => b.source.kind === 'ERP')?.externalKey,
        revisions: p.revisions.map((r) => {
          const card = manifest(r);
          return {
            ...card,
            state: r.state,
            createdAt: r.createdAt,
            profile: r.snapshot.profile.version,
            attributes: r.snapshot.attributes.map((a) => ({
              ...a,
              before: current?.attributes.find((o) => o.name === a.name)?.value,
            })),
            files: r.members.map(({ role, asset }) => ({
              role,
              name: asset.name,
              sha256: asset.sha256,
              origin: asset.origin,
              unchanged: published?.members.some(
                (m) => m.role === role && m.asset.sha256 === asset.sha256,
              ),
            })),
            modelHash: card.files.find((f) => f.role === 'model')?.sha256,
          };
        }),
      };
    });
  }
  async decide(
    siteId: number,
    approvedBy: number,
    id: number,
    action: string,
    expectedPublicationId?: number | null,
  ) {
    const r = await this.db.productRevision.findFirst({
      where: { id, product: { siteId } },
      include: detail,
    });
    if (!r) throw new NotFoundException();
    if (action === 'reject') {
      check(r.state === 'READY', 'STATE', 'Отклонить можно только кандидата.');
      return this.db.productRevision.update({
        where: { id, state: 'READY' },
        data: { state: 'REJECTED' },
      });
    }
    check(
      (action === 'publish' && r.state === 'READY') || (action === 'restore' && r.state === 'WITHDRAWN'),
      'STATE',
      'Недопустимый переход состояния редакции.',
    );
    const card = manifest(r);
    for (const f of [...card.files, ...r.members.map((m) => m.asset)]) await this.store.read(f.sha256);
    const productId = r.productId;
    return this.db
      .$transaction(async (tx) => {
        await tx.$queryRaw`SELECT id FROM "Product" WHERE id=${productId} FOR UPDATE`;
        // The UI supplies the exact history entry it compared, even when an
        // earlier revision was restored. Legacy scripts omit this optional check.
        if (expectedPublicationId !== undefined) {
          const live = await tx.publication.findFirst({
            where: { siteId, productId, supersededAt: null },
            select: { id: true },
          });
          check(
            (live?.id ?? null) === expectedPublicationId,
            'STALE_PUBLICATION',
            'Пока вы сравнивали редакции, публикация изменилась.',
            'Обновите страницу и повторно сравните редакции.',
          );
        }
        const now = new Date();
        await tx.publication.updateMany({
          where: { siteId, productId, supersededAt: null },
          data: { supersededAt: now },
        });
        await tx.productRevision.updateMany({
          where: { productId, state: 'PUBLISHED' },
          data: { state: 'WITHDRAWN' },
        });
        await tx.productRevision.update({ where: { id, state: r.state }, data: { state: 'PUBLISHED' } });
        return tx.publication.create({
          data: { siteId, productId, revisionId: id, approvedBy, manifest: json(card), createdAt: now },
        });
      })
      .catch((error: unknown) => {
        if (error instanceof Issue) throw error;
        throw new Issue(
          'WRITE',
          'Не удалось записать публикацию. Предыдущая редакция сохранена.',
          'Обновите страницу и повторите подтверждение.',
        );
      });
  }
  async catalog(slug: string) {
    const site = await this.db.usersSites.findUnique({
      where: { site_address: slug },
      select: {
        id: true,
        site_name: true,
        engineering: {
          select: {
            publications: {
              where: { supersededAt: null },
              orderBy: { productId: 'asc' },
              select: { manifest: true, id: true },
            },
          },
        },
      },
    });
    if (!site) throw new NotFoundException();
    return {
      site: site.site_name,
      items: (site.engineering?.publications || []).map((p) => {
        const card = p.manifest as unknown as Card;
        return {
          ...card,
          files: card.files.map((f) => ({
            ...f,
            url: '/engineering/public/' + slug + '/files/' + p.id + '/' + f.role,
          })),
        };
      }),
    };
  }
  async file(slug: string, id: number, role: string) {
    const pub = await this.db.publication.findFirst({
      where: { id, supersededAt: null, catalog: { site: { site_address: slug } } },
    });
    const item = (pub?.manifest as unknown as Card)?.files.find((f) => f.role === role);
    if (!item || !['model', 'passport', 'drawing', 'image'].includes(role)) throw new NotFoundException();
    return { item, data: await this.store.read(item.sha256) };
  }
}
