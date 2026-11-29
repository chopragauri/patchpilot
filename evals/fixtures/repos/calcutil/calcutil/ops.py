def add(a: float, b: float) -> float:
    return a + b


def sub(a: float, b: float) -> float:
    return a - b


def mul(a: float, b: float) -> float:
    return a * b


def div(a: float, b: float) -> float:
    if b == 0:
        raise ZeroDivisionError("division by zero")
    return a / b


def mean(values: list[float]) -> float:
    if not values:
        raise ValueError("empty")
    return sum(values) / len(values)


def median(values: list[float]) -> float:
    if not values:
        raise ValueError("empty")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2


def clamp(value: float, low: float, high: float) -> float:
    if low > high:
        raise ValueError("low greater than high")
    return min(max(value, low), high)


def percent(part: float, whole: float) -> float:
    if whole == 0:
        raise ZeroDivisionError("whole is zero")
    return (part / whole) * 100


def factorial(n: int) -> int:
    if n < 0:
        raise ValueError("negative")
    result = 1
    for factor in range(2, n + 1):
        result *= factor
    return result


def gcd(a: int, b: int) -> int:
    left, right = abs(a), abs(b)
    while right:
        left, right = right, left % right
    return left
