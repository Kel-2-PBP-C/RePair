from django import forms
from barter_details.models import Barter


class BarterForm(forms.ModelForm):
    thumbnail = forms.URLField(required=True)

    class Meta:
        model = Barter
        fields = [
            'title', 'description', 'thumbnail', 'condition',
            'item_location', 'item_replacement',
        ]
        labels = {
            'title': 'Nama Barang',
            'description': 'Deskripsi Barang',
            'thumbnail': 'URL Foto Barang',
            'condition': 'Kondisi Barang',
            'item_location': 'Lokasi Barang',
            'item_replacement': 'Barang yang Diinginkan (Opsional)',
        }
        widgets = {'description': forms.Textarea(attrs={'rows': 4})}
        