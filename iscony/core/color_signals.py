from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Tournament
from .services.category_colors import get_tournament_palette


@receiver(post_save, sender=Tournament)
def create_tournament_palette(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        get_tournament_palette(instance)
