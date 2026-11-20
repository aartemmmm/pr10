import type { Metadata } from "next";

import { MenuGrid } from "@/components/MenuGrid";
import { getMenuItems } from "@/lib/api";

export const metadata: Metadata = {
  title: "Меню",
  description: "Меню кампуса «Сириус.Еды». Посмотрите блюда и цены.",
};

export const revalidate = 60;

export default async function MenuPage() {
  return <MenuGrid items={await getMenuItems()} />;
}
