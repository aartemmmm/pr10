"use client";

import { useEffect, useState } from "react";

import { MenuGrid } from "@/components/MenuGrid";
import { PUBLIC_API_URL, type MenuItem } from "@/lib/api";

export default function MenuCsrPage() {
  const [items, setItems] = useState<MenuItem[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();

    async function loadMenu() {
      try {
        const response = await fetch(`${PUBLIC_API_URL}/menu/items`, {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`API вернул HTTP ${response.status}`);
        const data: MenuItem[] = await response.json();
        if (!controller.signal.aborted) setItems(data);
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      }
    }

    void loadMenu();
    return () => controller.abort();
  }, []);

  if (items) return <MenuGrid items={items} />;

  return (
    <main className="page-shell py-10">
      <h1 className="mb-6 text-4xl font-bold">Меню</h1>
      {failed ? (
        <p role="alert">Не удалось загрузить меню.</p>
      ) : (
        <p role="status">Загружаем меню…</p>
      )}
    </main>
  );
}
