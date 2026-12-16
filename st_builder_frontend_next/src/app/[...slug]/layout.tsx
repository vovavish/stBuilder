export const dynamic = 'force-dynamic'

export default function SlugLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    
    <html lang="ru">
      <body>
        {children}
      </body>
    </html>
  )
}