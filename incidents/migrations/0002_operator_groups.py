"""Groups for municipal staff, with permissions on reports only.

Neither group gets any permission on ``core`` or ``org``, so operators cannot
see or touch help requests, donation centers or volunteers.
"""
from django.contrib.auth.management import create_permissions
from django.db import migrations

OPERATORS = "Operadores de denuncias"
COORDINATORS = "Coordinadores de denuncias"

OPERATOR_PERMISSIONS = [
    "add_incident", "change_incident", "view_incident",
    "add_incidentphoto", "change_incidentphoto", "view_incidentphoto",
]
COORDINATOR_PERMISSIONS = OPERATOR_PERMISSIONS + ["delete_incident", "delete_incidentphoto", "assign_incident"]


def create_groups(apps, schema_editor):
    # Permissions are normally created after all migrations run; make sure
    # this app's exist now.
    app_config = apps.get_app_config("incidents")
    app_config.models_module = True
    create_permissions(app_config, verbosity=0)
    app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    for name, codenames in ((OPERATORS, OPERATOR_PERMISSIONS), (COORDINATORS, COORDINATOR_PERMISSIONS)):
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.set(
            Permission.objects.filter(content_type__app_label="incidents", codename__in=codenames)
        )


def delete_groups(apps, schema_editor):
    apps.get_model("auth", "Group").objects.filter(name__in=[OPERATORS, COORDINATORS]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("incidents", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [migrations.RunPython(create_groups, delete_groups)]
