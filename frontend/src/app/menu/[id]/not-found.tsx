import Link from "next/link";

export default function DishNotFound() {
  return (
    <main className="page-shell">
      <section className="error-card">
        <h1>Блюдо не найдено</h1>
        <Link className="button button--dark" href="/menu">Вернуться в меню</Link>
      </section>
    </main>
  );
}
