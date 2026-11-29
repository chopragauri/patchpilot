from dataclasses import dataclass


@dataclass
class Item:
    sku: str
    on_hand: int
    reserved: int
    unit_price: float


def normalize_sku(sku: str) -> str:
    return sku.strip().upper()


def add_stock(item: Item, qty: int) -> Item:
    if qty < 0:
        raise ValueError("qty")
    item.on_hand += qty
    return item


def remove_stock(item: Item, qty: int) -> Item:
    if qty < 0:
        raise ValueError("qty")
    available = item.on_hand - item.reserved
    if qty > available:
        raise ValueError("insufficient")
    item.on_hand -= qty
    return item


def reserve(item: Item, qty: int) -> Item:
    if qty < 0:
        raise ValueError("qty")
    available = item.on_hand - item.reserved
    if qty > available:
        raise ValueError("insufficient")
    item.reserved += qty
    return item


def release(item: Item, qty: int) -> Item:
    if qty < 0:
        raise ValueError("qty")
    if qty > item.reserved:
        raise ValueError("insufficient")
    item.reserved -= qty
    return item


def total_value(items: list[Item]) -> float:
    return sum(item.on_hand * item.unit_price for item in items)


def low_stock(items: list[Item], threshold: int) -> list[str]:
    return [item.sku for item in items if (item.on_hand - item.reserved) <= threshold]


def transfer(source: Item, dest: Item, qty: int) -> None:
    remove_stock(source, qty)
    add_stock(dest, qty)


def discounted_total(price: float, percent_off: float) -> float:
    if percent_off < 0 or percent_off > 100:
        raise ValueError("percent")
    return price * (1 - percent_off / 100)


def receipt_total(subtotal: float, tax_rate: float) -> float:
    if tax_rate < 0:
        raise ValueError("tax")
    return subtotal * (1 + tax_rate)
