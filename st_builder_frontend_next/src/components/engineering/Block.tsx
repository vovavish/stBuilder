'use client';
import { useNode } from '@craftjs/core';
import { useParams } from 'next/navigation';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { Catalog, BlockProps } from './Catalog';

export function EngineeringBlock({ kind = 'catalog', productId }: BlockProps) {
  const {
    connectors: { connect, drag },
    actions: { setProp },
  } = useNode();
  const params = useParams();
  const [site, set] = useState<{ slug: string; products: { id: number; code: string }[] }>();
  useEffect(() => {
    let active = true;
    if (params.pageId)
      api
        .get('/pages/getPage/' + params.pageId)
        .then((r) => api.get('/engineering/sites/' + r.data.user_site_id))
        .then((r) => {
          if (active) set(r.data);
        })
        .catch(() => {});
    return () => {
      active = false;
    };
  }, [params.pageId]);
  return (
    <div
      ref={(el) => {
        if (el) connect(drag(el));
      }}
      style={{ width: '100%', border: '1px dashed #709caa', fontFamily: 'Arial' }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          background: '#e6f2f3',
          padding: '10px 18px',
          color: '#15595e',
          fontSize: 14,
        }}
      >
        <b>{kind === 'catalog' ? 'Инженерный каталог' : 'Карточка изделия'}</b>
        {kind === 'card' ? (
          <select
            aria-label="Выберите изделие"
            value={productId || ''}
            onMouseDown={(e) => e.stopPropagation()}
            onChange={(e) =>
              setProp((p: BlockProps) => {
                p.productId = Number(e.target.value);
              })
            }
          >
            <option value="">Выберите изделие</option>
            {site?.products.map((x) => (
              <option key={x.id} value={x.id}>
                {x.code}
              </option>
            ))}
          </select>
        ) : (
          <span>Все опубликованные изделия сайта</span>
        )}
      </div>
      {site?.slug && (kind === 'catalog' || productId) ? (
        <Catalog slug={site.slug} kind={kind} productId={productId} />
      ) : (
        <p style={{ padding: 24 }}>Укажите изделие для предпросмотра опубликованных данных.</p>
      )}
    </div>
  );
}
EngineeringBlock.craft = { displayName: 'Инженерные данные', props: { kind: 'catalog', productId: 0 } };
