from django.utils import timezone
from rest_framework import serializers

from incidents.models import Incident


class IncidentDetailSerializer(serializers.ModelSerializer):
    lat = serializers.SerializerMethodField()
    lng = serializers.SerializerMethodField()
    kinds_display = serializers.CharField(read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    created_by = serializers.StringRelatedField()
    photos = serializers.SerializerMethodField()
    reported_at = serializers.SerializerMethodField()

    class Meta:
        model = Incident
        fields = [
            "id", "kinds", "kinds_display", "priority", "priority_display", "status", "status_display",
            "address", "city", "description", "reporter_name", "reporter_phone", "source",
            "reported_at", "resolved_at", "created_by", "duplicate_of", "lat", "lng", "photos",
        ]

    def get_lat(self, incident):
        return incident.location.y

    def get_lng(self, incident):
        return incident.location.x

    def get_reported_at(self, incident):
        return timezone.localtime(incident.reported_at).isoformat()

    def get_photos(self, incident):
        return [
            {"url": photo.image.url, "thumb": photo.thumb_url, "kind": photo.kind}
            for photo in incident.photos.all()
        ]
