export default function MenuLoading() {
  return (
    <main className="page-shell loading-page" aria-busy="true">
      <p role="status">Загружаем меню…</p>
      <div className="loading-grid" aria-hidden="true">
        {Array.from({ length: 6 }, (_, index) => (
          <div key={index} className="loading-card">
            <div className="skeleton loading-card__art bg-stone-200 animate-pulse" />
            <div className="skeleton loading-card__line bg-stone-200 animate-pulse" />
          </div>
        ))}
      </div>
    </main>
  );
}
