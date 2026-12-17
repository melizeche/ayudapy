from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer, GeoModelSerializer

from org.models import DonationCenter

class DonationCenterSerializer(GeoModelSerializer):
    class Meta:
        model = DonationCenter
        fields = ['id', 'name', 'description', 'contact_name', 'phone', 'schedule', 'source_url', 'end_date', 'location', 'address', 'city', 'city_code', 'active', 'added']
        geo_field = 'location'

class DonationCenterGeoJSONSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = DonationCenter
        fields = ['pk', 'name', 'description', 'contact_name', 'phone', 'schedule', 'source_url', 'end_date', 'location', 'address', 'city', 'city_code', 'active', 'added']
        geo_field = 'location'