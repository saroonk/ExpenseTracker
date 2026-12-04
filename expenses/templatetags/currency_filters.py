from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def inr(value):
    """Format a numeric value in Indian Rupees with Indian digit grouping."""
    try:
        amount = Decimal(value).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return value

    sign = '-' if amount < 0 else ''
    amount = abs(amount)
    integer_part, decimal_part = f'{amount:.2f}'.split('.')

    if len(integer_part) > 3:
        last_three = integer_part[-3:]
        rest = integer_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted_int = ','.join(reversed(groups)) + ',' + last_three
    else:
        formatted_int = integer_part

    return f'{sign}₹{formatted_int}.{decimal_part}'
