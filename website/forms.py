from django import forms

from gymsettings.models import GymSettings
from gymsettings.validators import validate_image

from .images import shrink
from .models import GalleryAlbum, GalleryImage

COLOR = forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"})


class DesignForm(forms.ModelForm):
    """The gym owner's own look for the public website."""

    class Meta:
        model = GymSettings
        fields = ["site_layout", "site_palette", "primary_color", "secondary_color", "accent_color", "site_font",
                  "site_mode", "hero_headline", "tagline", "about", "logo", "hero_image", "site_sections"]
        widgets = {"site_layout": forms.RadioSelect, "primary_color": COLOR, "secondary_color": COLOR,
                   "accent_color": COLOR, "site_sections": forms.HiddenInput,
                   "about": forms.Textarea(attrs={"rows": 4})}
        labels = {"hero_image": "Hero / cover photo", "about": "About the gym"}

    def clean_site_sections(self):
        valid = {k for k, _ in GymSettings.SECTIONS}
        picked = []
        for s in (self.cleaned_data.get("site_sections") or "").split(","):
            if s in valid and s not in picked:
                picked.append(s)
        return ",".join(picked)

    def save(self, commit=True):
        gym = super().save(commit=False)
        gym.apply_palette()  # a preset overrides the three colours; "custom" keeps what was picked
        if commit:
            gym.save()
        return gym


class AlbumForm(forms.ModelForm):
    class Meta:
        model = GalleryAlbum
        fields = ["title", "event_date", "description", "is_public"]
        widgets = {"event_date": forms.DateInput(attrs={"type": "date"}),
                   "description": forms.Textarea(attrs={"rows": 3})}


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultiImageField(forms.ImageField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        if not files:
            if self.required:
                raise forms.ValidationError("Choose at least one photo.")
            return []
        if len(files) > 40:
            raise forms.ValidationError("Up to 40 photos at a time, please.")
        out = []
        for f in files:
            validate_image(f)
            out.append(super().clean(f, initial))
        return out


class UploadForm(forms.Form):
    photos = MultiImageField(label="Photos", help_text="Select many at once. Big phone photos are resized "
                                                       "automatically. JPG, PNG, WEBP or GIF, max 5 MB each.",
                             widget=MultipleFileInput(attrs={"accept": "image/*", "multiple": True}))

    def save(self, album):
        start = (album.images.order_by("-order").values_list("order", flat=True).first() or 0) + 1
        made = [GalleryImage.objects.create(album=album, image=shrink(f), order=start + i)
                for i, f in enumerate(self.cleaned_data["photos"])]
        if album.cover_id is None and made:
            album.cover = made[0]
            album.save(update_fields=["cover"])
        return made
