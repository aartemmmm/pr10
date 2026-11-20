import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { AddToCartButton } from "@/components/AddToCartButton";
import { DishArtwork } from "@/components/DishArtwork";
import { formatPrice, getMenuItem } from "@/lib/api";
import { presentDish } from "@/lib/presentation";

type PageProps = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { id } = await params;
  const item = await getMenuItem(id);
  if (!item) return { title: "Блюдо не найдено" };

  const description = `${item.name} — ${formatPrice(item.price)} в меню «Сириус.Еды».`;
  const url = `/menu/${item.id}`;
  return {
    title: item.name,
    description,
    alternates: { canonical: url },
    openGraph: {
      title: item.name,
      description,
      url,
      type: "website",
    },
  };
}

export default async function MenuItemPage({ params }: PageProps) {
  const { id } = await params;
  const item = await getMenuItem(id);
  if (!item) notFound();

  const art = presentDish(item);
  const category = item.category ?? "Меню";
  return (
    <main className="page-shell detail-page">
      <nav className="breadcrumbs" aria-label="Путь к блюду">
        <Link href="/menu">← Назад к меню</Link>
      </nav>
      <article className="detail-card">
        <div className="detail-card__art">
          <DishArtwork emoji={art.emoji} tone={art.tone} category={category} />
        </div>
        <div className="detail-card__info">
          <h1>{item.name}</h1>
          <div className="detail-price-row">
            <strong className="detail-price">{formatPrice(item.price)}</strong>
          </div>
          <AddToCartButton available={item.is_available !== false} />
        </div>
      </article>
    </main>
  );
}
