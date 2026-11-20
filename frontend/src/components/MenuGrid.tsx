import { DishCard } from "@/components/DishCard";
import type { MenuItem } from "@/lib/api";

export function MenuGrid({ items }: { items: MenuItem[] }) {
  return (
    <main className="page-shell py-10">
      <section className="menu-section" id="menu">
        <h1 className="mb-6 text-4xl font-bold">Меню</h1>
        {items.length === 0 ? (
          <p>Блюд пока нет.</p>
        ) : (
          <div className="dish-grid">
            {items.map((item) => <DishCard key={item.id} item={item} />)}
          </div>
        )}
      </section>
    </main>
  );
}
