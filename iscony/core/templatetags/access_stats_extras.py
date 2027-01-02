"""アクセス統計の回数・台数の表示。"""
from django import template

register = template.Library()


@register.filter
def access_count(value):
    """整数の回数・台数を3桁カンマ区切りにする。"""
    return format(value, ",d")
