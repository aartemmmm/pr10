"""Фильтр JSON stdout без зависимости от jq. Неверный JSON считается ошибкой."""

import json
import sys


def main():
    wanted = sys.argv[1] if len(sys.argv) > 1 else "demo-42"
    found = 0
    invalid = 0
    for number, line in enumerate(sys.stdin, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("Ожидался JSON-объект")
        except (ValueError, TypeError):
            invalid += 1
            print(f"Строка {number}: неверный JSON", file=sys.stderr)
            continue
        if event.get("correlation_id") == wanted:
            print(json.dumps(event, ensure_ascii=False))
            found += 1
    if not found:
        print(f"Не найден correlation_id={wanted}", file=sys.stderr)
    return 1 if invalid or not found else 0


if __name__ == "__main__":
    raise SystemExit(main())
