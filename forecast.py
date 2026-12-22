"""Математика заказа: прогноз спроса, страховой запас и распределение денег. Чистые функции без базы.

Поставщик приезжает каждое утро, поэтому один заказ должен закрыть спрос одного дня.
"""
from math import ceil, sqrt
from statistics import NormalDist, fmean, stdev

NORMAL = NormalDist()
# Сколько последних дней помним и сколько наблюдений нужно, чтобы сравнивать методы.
WINDOW = 28
ENOUGH = 5
SURE = 2
# Во что обходится лишний килограмм до следующего дня, % закупочной цены. Допущение игры.
HOLD = 5
LIMITS = 1, 60


def smooth(alpha):
    def predict(past, start):
        level = start
        for x in past:
            level += alpha * (x - level)
        return level
    return predict


def average(days):
    return lambda past, start: fmean(past[-days:]) if past else start


def steady(past, start):
    """Среднее за всё окно. Стартовая оценка весит как один день, чтобы первый день не решал всё."""
    return fmean([start, *past])


# Первый метод основной: при ровном спросе он точнее всех. Остальные быстрее замечают перемены.
METHODS = {
    f"Среднее за {WINDOW} дней": steady,
    "Среднее за 7 дней": average(7),
    "Среднее за 3 дня": average(3),
    "Сглаживание 0,2": smooth(0.2),
    "Сглаживание 0,4": smooth(0.4),
}


def first_guess(customers, pack, products):
    """Данных нет: покупатель с равной вероятностью берёт любой товар, от 1 до pack кг."""
    return customers * (pack + 1) / 2 / products


def errors(method, past, start):
    """Проверка на прошлом: каждый день предсказываем только по дням до него."""
    return [x - method(past[:i], start) for i, x in enumerate(past)]


def choose(misses):
    """Меняем основной метод, только если соперник выигрывает заметно: разница квадратов ошибок
    больше SURE своих стандартных ошибок. Иначе победитель часто случаен."""
    names = list(misses)
    base, best, gain = misses[names[0]], names[0], 0
    if len(base) < ENOUGH:
        return best
    for name in names[1:]:
        diff = [a * a - b * b for a, b in zip(base, misses[name])]
        mean = fmean(diff)
        if mean > gain and mean > SURE * stdev(diff) / sqrt(len(diff)):
            best, gain = name, mean
    return best


def predict(past, start, pack):
    """past — спрос по дням от старых к новым, start — оценка до первых данных."""
    past = past[-WINDOW:]
    # Ошибка первого дня у всех методов одна, она говорит о стартовой оценке, а не о методе.
    misses = {name: errors(method, past, start)[1:] for name, method in METHODS.items()}
    scores = {name: sqrt(fmean(e * e for e in es)) if es else None for name, es in misses.items()}
    best = choose(misses)
    low, high = LIMITS
    mean = max(low, min(high, METHODS[best](past, start)))
    # Пока ошибок мало, разброс берём из теории: поток чеков Пуассона, в чеке от 1 до pack кг.
    # Теория весит как ENOUGH дней, дальше её вытесняют настоящие ошибки.
    theory = mean * (2 * pack + 1) / 3
    seen = misses[best]
    sigma = sqrt((ENOUGH * theory + sum(e * e for e in seen)) / (ENOUGH + len(seen)))
    return dict(forecast=round(mean, 2), sigma=round(sigma, 2), method=best,
                methods=[dict(name=name, error=None if s is None else round(s, 2)) for name, s in scores.items()])


def stakes(cost, price, tax):
    """Сколько теряем на килограмме, которого не хватило, и на лишнем."""
    return price * (1 - tax / 100) - cost, cost * HOLD / 100


def service(cost, price, tax):
    """Задача газетчика: с какой вероятностью выгодно закрыть спрос целиком."""
    short, extra = stakes(cost, price, tax)
    return short / (short + extra)


def goal(forecast, sigma, level):
    """Запас на утро: средний спрос и страховой запас."""
    return max(1, ceil(round(forecast + NORMAL.inv_cdf(level) * sigma, 6)))


def share_out(wishes, budget, tax):
    """Делит деньги по килограмму туда, где рубль принесёт больше ожидаемой прибыли.

    wishes — товары с полями want (сколько хотим), have (что уже будет утром), cost, price, forecast, sigma.
    Килограмм номер x продастся с вероятностью P(спрос ≥ x), она убывает, поэтому жадный выбор здесь подходит.
    """
    queue = []
    for i, p in enumerate(wishes):
        short, extra = stakes(p["cost"], p["price"], tax)
        demand = NormalDist(p["forecast"], p["sigma"])
        for k in range(1, p["want"] + 1):
            chance = 1 - demand.cdf(p["have"] + k - 0.5)
            queue.append((-((short + extra) * chance - extra) / p["cost"], k, i))
    given = [0] * len(wishes)
    for _, k, i in sorted(queue):
        cost = wishes[i]["cost"]
        if cost <= budget and given[i] == k - 1:
            given[i], budget = k, budget - cost
    return given


def expected_sales(forecast, sigma, stock):
    """Сколько в среднем продадим, если утром на полке stock кг: E[min(спрос, запас)]."""
    z = (stock - forecast) / sigma
    lost = sigma * (NORMAL.pdf(z) - z * (1 - NORMAL.cdf(z)))
    return max(0, min(stock, forecast - lost))
