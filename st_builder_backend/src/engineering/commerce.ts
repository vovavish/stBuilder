import { Injectable } from '@nestjs/common';
import { PrismaService } from '../prisma/prisma.service';
import { ERPConfig, Sources, fetchLocal } from './sources';
import { check, hash, keyOK, Issue } from './contracts';

export class ERPNext {
  constructor(public config: ERPConfig) {}
  async request(type: string, params: Record<string, string>, body?: object) {
    const base = process.env.ERPNEXT_API || 'http://127.0.0.1:18002';
    const url = base + '/api/resource/' + encodeURIComponent(type) + '?' + new URLSearchParams(params);
    const response = await fetchLocal(
      url,
      {
        method: body ? 'POST' : 'GET',
        headers: {
          'X-Frappe-Site-Name': 'vkr.local',
          Authorization: 'token ' + this.config.token,
          'Content-Type': 'application/json',
        },
        body: body ? JSON.stringify(body) : undefined,
      },
      8000,
    );
    return (await response.json()).data;
  }
  async find(type: string, filters: Record<string, string | number>, fields: string[]) {
    return this.request(type, {
      filters: JSON.stringify(filters),
      fields: JSON.stringify(fields),
      limit_page_length: '2',
    });
  }
  async offer(code: string) {
    const { warehouse, priceList } = this.config;
    const [prices, stock] = await Promise.all([
      this.find('Item Price', { item_code: code, price_list: priceList, selling: 1 }, [
        'price_list_rate',
        'currency',
        'uom',
        'valid_from',
        'valid_upto',
      ]),
      this.find('Bin', { item_code: code, warehouse }, ['actual_qty']),
    ]);
    const today = new Intl.DateTimeFormat('sv-SE', {
      timeZone: process.env.ERP_TIME_ZONE || 'Europe/Moscow',
    }).format(new Date());
    check(
      prices.length === 1 &&
        stock.length === 1 &&
        prices[0].uom === 'Nos' &&
        (!prices[0].valid_from || prices[0].valid_from <= today) &&
        (!prices[0].valid_upto || prices[0].valid_upto >= today),
      'ERP_DATA',
      'Нет однозначной действующей цены или складской записи.',
      'Проверьте товар, единицу Nos, склад и прайс-лист.',
    );
    const price = Number(prices[0].price_list_rate),
      quantity = Number(stock[0].actual_qty);
    check(
      price >= 0 &&
        Number.isFinite(price) &&
        Number.isFinite(quantity) &&
        /^[A-Z]{3}$/.test(prices[0].currency),
      'ERP_DATA',
      'Неверное значение цены или остатка.',
    );
    return { warehouse, price, currency: String(prices[0].currency), quantity };
  }
  async lookup(key: string) {
    const rows = await this.find('Sales Order', { custom_site_request: key }, ['name', 'docstatus']);
    check(
      rows.length <= 1 && (!rows.length || rows[0].docstatus === 0),
      'ORDER',
      'Заявка уже обработана.',
      'Уточните её статус у предприятия.',
    );
    return rows[0]?.name as string | undefined;
  }
  async draft(key: string, code: string, qty: number, contact: string, confirmed: number) {
    const existing = await this.lookup(key);
    if (existing) return existing;
    const { company, customer, priceList, warehouse } = this.config;
    const { price, currency, quantity } = await this.offer(code);
    check(
      price === confirmed && quantity >= qty,
      'OFFER',
      'Цена или остаток изменились.',
      'Обновите предложение.',
    );
    try {
      const doc = await this.request(
        'Sales Order',
        {},
        {
          docstatus: 0,
          company,
          customer,
          currency,
          selling_price_list: priceList,
          custom_site_request: key,
          custom_request_contact: contact,
          delivery_date: new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10),
          items: [{ item_code: code, qty, rate: price, warehouse, uom: 'Nos' }],
        },
      );
      check(
        doc.docstatus === 0 &&
          doc.custom_site_request === key &&
          doc.items[0].item_code === code &&
          +doc.items[0].qty === qty &&
          +doc.items[0].rate === price,
        'ORDER',
        'Результат регистрации не подтверждён.',
      );
      return doc.name as string;
    } catch (e) {
      if (e instanceof Issue && e.code === 'ORDER') throw e;
      const saved = await this.lookup(key);
      if (!saved) throw e;
      return saved;
    }
  }
}

@Injectable()
export class Commerce {
  constructor(
    private db: PrismaService,
    private sources: Sources,
  ) {}
  async bind(siteId: number, productId: number, code: string) {
    const source = await this.sources.require(siteId, 'ERP');
    check(
      keyOK(code) && (await this.db.product.findFirst({ where: { id: productId, siteId } })),
      'BIND',
      'Не определена позиция.',
    );
    const offer = await new ERPNext(await this.sources.read<ERPConfig>(source)).offer(code);
    const old = await this.db.externalBinding.findFirst({
      where: { sourceId: source.id, OR: [{ productId }, { externalKey: code }] },
    });
    check(
      !old || (old.productId === productId && old.externalKey === code),
      'BIND',
      'Позиция уже связана с другим изделием.',
    );
    if (!old)
      await this.db.externalBinding.create({
        data: { productId, sourceId: source.id, externalKey: code },
      });
    return this.db.commercialSnapshot.create({ data: { productId, ...offer } });
  }
  async active(slug: string, productId: number) {
    const binding = await this.db.externalBinding.findFirst({
      where: {
        productId,
        source: { kind: 'ERP', catalog: { site: { site_address: slug } } },
        product: { publications: { some: { supersededAt: null } } },
      },
      include: { source: true },
    });
    if (!binding) return null;
    return {
      code: binding.externalKey,
      siteId: binding.source.siteId,
      erp: new ERPNext(await this.sources.read<ERPConfig>(binding.source)),
    };
  }
  async quote(slug: string, id: number) {
    try {
      const ref = await this.active(slug, id);
      if (!ref) return { state: 'UNLINKED' };
      const offer = await ref.erp.offer(ref.code);
      const row = await this.db.commercialSnapshot.create({ data: { ...offer, productId: id } });
      return { state: 'CONFIRMED', ...offer, checkedAt: row.checkedAt };
    } catch {
      return { state: 'UNCONFIRMED' };
    }
  }
  async order(slug: string, id: number, b: { key: string; contact: string; qty: number; price: number }) {
    check(
      /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i.test(b.key) &&
        typeof b.contact === 'string' &&
        /^[^@\s<>]{1,60}@[^@\s<>]{1,60}\.[a-z]{2,12}$/i.test(b.contact) &&
        Number.isSafeInteger(b.qty) &&
        b.qty >= 1 &&
        b.qty <= 1000 &&
        Number.isFinite(b.price),
      'INPUT',
      'Проверьте адрес почты, количество и цену.',
    );
    const ref = await this.active(slug, id);
    check(ref, 'BIND', 'Нет активной позиции.');
    const siteId = ref.siteId,
      externalKey = b.key;
    const fingerprint = hash(JSON.stringify([id, ref.code, b.qty, b.price, b.contact]));
    const saved = await this.db.customerRequest.upsert({
      where: { siteId_externalKey: { siteId, externalKey } },
      create: { siteId, externalKey, fingerprint },
      update: {},
    });
    check(saved.fingerprint === fingerprint, 'KEY', 'Ключ относится к другой заявке.');
    if (saved.orderNo) return { order: saved.orderNo };
    const orderNo = await ref.erp.draft(saved.id, ref.code, b.qty, b.contact, b.price);
    await this.db.customerRequest.update({ where: { id: saved.id }, data: { orderNo } });
    return { order: orderNo };
  }
}
