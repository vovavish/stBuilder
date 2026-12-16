export const siteDomain = process.env.NEXT_PUBLIC_SITE_DOMAIN || 'stbuilder.ru';

export function publishedUrlFor(address: string, slug: string) {
  const protocol = /^localhost(:\d+)?$/.test(siteDomain) ? 'http' : 'https';
  return `${protocol}://${address}.${siteDomain}/${slug}`;
}
