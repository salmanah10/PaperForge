from django.contrib import admin

from .models import Chunk, Material

admin.site.register(Material)
admin.site.register(Chunk)
