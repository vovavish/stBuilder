import { UserSiteResponse } from "@/types/response/UserSiteResponse";
import { FC, SyntheticEvent } from "react";
import Link from "next/link";
import { PanelsTopLeft, Plus, ArrowUpRight, Box } from 'lucide-react';
import { siteDomain } from '@/lib/siteUrl';
import styles from './sites-list.module.scss';

type SitesListUIProps = {
  sitesList: UserSiteResponse[];
  onEditSiteClick: (e: SyntheticEvent, siteId: string) => void;
};

export const SitesListUI: FC<SitesListUIProps> = ({ sitesList, onEditSiteClick }) => (
  <main className={styles.container}>
    <div className={styles.top}>
      <div><p>Рабочая область</p><h1>Ваши сайты</h1></div>
      <Link href="/sites/create-site" className={styles.createButton}><Plus size={18}/>Создать новый сайт</Link>
    </div>
    {!sitesList.length?<div className={styles.empty}>
      <PanelsTopLeft size={33}/><h2>Добавьте сайт предприятия</h2>
      <p>Создайте страницы, подключите инженерные данные и выберите изделия для публикации.</p>
    </div>:<div className={styles.siteGrid}>
      {sitesList.map(site=>(
        <article className={styles.siteCard} key={site.id}>
          <PanelsTopLeft size={24} color="#077475"/>
          <h2>{site.site_name}</h2>
          <p>{site.site_address}.{siteDomain}</p>
          <div className={styles.links}>
            <button onClick={e=>onEditSiteClick(e,site.id)}>Редактировать сайт <ArrowUpRight size={17}/></button>
            <Link href={'/sites/'+site.id+'/engineering'}><Box size={17}/>Инженерный каталог</Link>
          </div>
        </article>
      ))}
    </div>}
  </main>
);
