"""initial schema

Revision ID: 0001
Revises: (none)
Create Date: 2026-12-05 06:45:05.319463
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0001'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('organizations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_organizations')),
    sa.UniqueConstraint('code', name=op.f('uq_organizations_code'))
    )
    op.create_table('permissions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=80), nullable=False),
    sa.Column('description', sa.String(length=300), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_permissions')),
    sa.UniqueConstraint('code', name=op.f('uq_permissions_code'))
    )
    op.create_table('roles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=40), nullable=False),
    sa.Column('display_name', sa.String(length=80), nullable=False),
    sa.Column('description', sa.String(length=300), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_roles')),
    sa.UniqueConstraint('name', name=op.f('uq_roles_name'))
    )
    op.create_table('role_permissions',
    sa.Column('role_id', sa.Integer(), nullable=False),
    sa.Column('permission_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['permission_id'], ['permissions.id'], name=op.f('fk_role_permissions_permission_id_permissions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['role_id'], ['roles.id'], name=op.f('fk_role_permissions_role_id_roles'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('role_id', 'permission_id', name=op.f('pk_role_permissions'))
    )
    op.create_table('sites',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('address', sa.String(length=500), nullable=True),
    sa.Column('city', sa.String(length=120), nullable=True),
    sa.Column('country', sa.String(length=120), nullable=True),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('contact_name', sa.String(length=200), nullable=True),
    sa.Column('contact_phone', sa.String(length=60), nullable=True),
    sa.Column('contact_email', sa.String(length=254), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_sites_organization_id_organizations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sites')),
    sa.UniqueConstraint('code', name=op.f('uq_sites_code'))
    )
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=64), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('full_name', sa.String(length=200), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('role_id', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('must_change_password', sa.Boolean(), nullable=False),
    sa.Column('failed_login_count', sa.Integer(), nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('password_changed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deactivated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_users_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['role_id'], ['roles.id'], name=op.f('fk_users_role_id_roles'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email')),
    sa.UniqueConstraint('username', name=op.f('uq_users_username'))
    )
    op.create_index(op.f('ix_users_role_id'), 'users', ['role_id'], unique=False)
    op.create_table('audit_events',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('actor_type', sa.Enum('user', 'system', 'device', name='actor_type', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('actor_user_id', sa.Integer(), nullable=True),
    sa.Column('actor_name', sa.String(length=120), nullable=False),
    sa.Column('action', sa.String(length=80), nullable=False),
    sa.Column('entity_type', sa.String(length=60), nullable=False),
    sa.Column('entity_id', sa.String(length=64), nullable=True),
    sa.Column('entity_label', sa.String(length=200), nullable=True),
    sa.Column('previous_value', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('new_value', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('ip_address', sa.String(length=64), nullable=True),
    sa.Column('request_id', sa.String(length=64), nullable=True),
    sa.Column('prev_hash', sa.String(length=64), nullable=True),
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], name=op.f('fk_audit_events_actor_user_id_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_events'))
    )
    op.create_index('ix_audit_actor_user', 'audit_events', ['actor_user_id'], unique=False)
    op.create_index('ix_audit_entity', 'audit_events', ['entity_type', 'entity_id'], unique=False)
    op.create_index(op.f('ix_audit_events_action'), 'audit_events', ['action'], unique=False)
    op.create_index('ix_audit_occurred_at', 'audit_events', ['occurred_at'], unique=False)
    op.create_table('facilities',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('site_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('facility_type', sa.Enum('warehouse', 'distribution_center', 'pharmacy', 'hospital', 'clinic', 'laboratory', 'other', name='facility_type', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['site_id'], ['sites.id'], name=op.f('fk_facilities_site_id_sites'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_facilities')),
    sa.UniqueConstraint('code', name=op.f('uq_facilities_code'))
    )
    op.create_index(op.f('ix_facilities_site_id'), 'facilities', ['site_id'], unique=False)
    op.create_table('monitoring_profiles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_monitoring_profiles_created_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_monitoring_profiles')),
    sa.UniqueConstraint('name', name=op.f('uq_monitoring_profiles_name'))
    )
    op.create_table('system_settings',
    sa.Column('key', sa.String(length=80), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], name=op.f('fk_system_settings_updated_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_system_settings'))
    )
    op.create_table('user_sessions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_reason', sa.String(length=60), nullable=True),
    sa.Column('ip_address', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=300), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_sessions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_sessions'))
    )
    op.create_index(op.f('ix_user_sessions_user_id'), 'user_sessions', ['user_id'], unique=False)
    op.create_table('monitored_areas',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('facility_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('area_type', sa.Enum('refrigerator', 'vaccine_refrigerator', 'freezer', 'ultra_low_freezer', 'cold_room', 'warehouse_zone', 'laboratory', 'other', name='area_type', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['facility_id'], ['facilities.id'], name=op.f('fk_monitored_areas_facility_id_facilities'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_monitored_areas')),
    sa.UniqueConstraint('code', name=op.f('uq_monitored_areas_code'))
    )
    op.create_index(op.f('ix_monitored_areas_facility_id'), 'monitored_areas', ['facility_id'], unique=False)
    op.create_table('monitoring_profile_versions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('profile_id', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('temp_min_c', sa.Float(), nullable=False),
    sa.Column('temp_max_c', sa.Float(), nullable=False),
    sa.Column('humidity_min_rh', sa.Float(), nullable=True),
    sa.Column('humidity_max_rh', sa.Float(), nullable=True),
    sa.Column('excursion_delay_seconds', sa.Integer(), nullable=False),
    sa.Column('recovery_delay_seconds', sa.Integer(), nullable=False),
    sa.Column('temp_hysteresis_c', sa.Float(), nullable=False),
    sa.Column('humidity_hysteresis_rh', sa.Float(), nullable=False),
    sa.Column('measurement_interval_seconds', sa.Integer(), nullable=False),
    sa.Column('door_open_alert_seconds', sa.Integer(), nullable=True),
    sa.Column('effective_from', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('excursion_delay_seconds >= 0 AND recovery_delay_seconds >= 0', name=op.f('ck_monitoring_profile_versions_delays')),
    sa.CheckConstraint('humidity_min_rh IS NULL OR humidity_max_rh IS NULL OR humidity_min_rh < humidity_max_rh', name=op.f('ck_monitoring_profile_versions_humidity_range')),
    sa.CheckConstraint('temp_min_c < temp_max_c', name=op.f('ck_monitoring_profile_versions_temp_range')),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_monitoring_profile_versions_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['profile_id'], ['monitoring_profiles.id'], name=op.f('fk_monitoring_profile_versions_profile_id_monitoring_profiles'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_monitoring_profile_versions')),
    sa.UniqueConstraint('profile_id', 'version', name=op.f('uq_monitoring_profile_versions_profile_id_version'))
    )
    op.create_index('ix_profile_versions_effective', 'monitoring_profile_versions', ['profile_id', 'effective_from'], unique=False)
    op.create_table('devices',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_uid', sa.String(length=64), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('manufacturer', sa.String(length=120), nullable=True),
    sa.Column('model', sa.String(length=120), nullable=True),
    sa.Column('serial_number', sa.String(length=120), nullable=True),
    sa.Column('device_type', sa.Enum('temperature_sensor', 'temperature_humidity_sensor', 'gateway', name='device_type', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('area_id', sa.Integer(), nullable=True),
    sa.Column('gateway_id', sa.Integer(), nullable=True),
    sa.Column('installation_date', sa.Date(), nullable=True),
    sa.Column('measurement_interval_seconds', sa.Integer(), nullable=False),
    sa.Column('heartbeat_timeout_seconds', sa.Integer(), nullable=True),
    sa.Column('communication_protocol', sa.Enum('mqtt', 'mqtt_via_gateway', name='communication_protocol', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('admin_state', sa.Enum('active', 'maintenance', 'disabled', name='admin_state', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('admin_state_reason', sa.Text(), nullable=True),
    sa.Column('is_simulated', sa.Boolean(), nullable=False),
    sa.Column('firmware_version', sa.String(length=60), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['area_id'], ['monitored_areas.id'], name=op.f('fk_devices_area_id_monitored_areas'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_devices_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['gateway_id'], ['devices.id'], name=op.f('fk_devices_gateway_id_devices'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_devices')),
    sa.UniqueConstraint('device_uid', name=op.f('uq_devices_device_uid'))
    )
    op.create_index(op.f('ix_devices_area_id'), 'devices', ['area_id'], unique=False)
    op.create_index(op.f('ix_devices_gateway_id'), 'devices', ['gateway_id'], unique=False)
    op.create_table('profile_assignments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('area_id', sa.Integer(), nullable=False),
    sa.Column('profile_id', sa.Integer(), nullable=False),
    sa.Column('effective_from', sa.DateTime(timezone=True), nullable=False),
    sa.Column('effective_to', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('assigned_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['area_id'], ['monitored_areas.id'], name=op.f('fk_profile_assignments_area_id_monitored_areas'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['assigned_by_id'], ['users.id'], name=op.f('fk_profile_assignments_assigned_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['profile_id'], ['monitoring_profiles.id'], name=op.f('fk_profile_assignments_profile_id_monitoring_profiles'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_profile_assignments'))
    )
    op.create_index('ix_profile_assignments_area_effective', 'profile_assignments', ['area_id', 'effective_from'], unique=False)
    op.create_index('uq_profile_assignments_open_area', 'profile_assignments', ['area_id'], unique=True, postgresql_where=sa.text('effective_to IS NULL'))
    op.create_table('calibration_records',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('calibrated_on', sa.Date(), nullable=False),
    sa.Column('due_on', sa.Date(), nullable=False),
    sa.Column('provider', sa.String(length=200), nullable=False),
    sa.Column('certificate_reference', sa.String(length=120), nullable=False),
    sa.Column('result', sa.Enum('pass', 'fail', 'adjusted', name='calibration_result', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('accuracy', sa.String(length=120), nullable=True),
    sa.Column('measurement_results', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('due_on > calibrated_on', name=op.f('ck_calibration_records_due_after_calibration')),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_calibration_records_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_calibration_records_device_id_devices'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], name=op.f('fk_calibration_records_updated_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_calibration_records'))
    )
    op.create_index('ix_calibration_device_date', 'calibration_records', ['device_id', 'calibrated_on'], unique=False)
    op.create_table('device_credentials',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('mqtt_username', sa.String(length=64), nullable=False),
    sa.Column('secret_hash', sa.String(length=255), nullable=False),
    sa.Column('secret_hint', sa.String(length=8), nullable=False),
    sa.Column('broker_provisioned', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_by_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_device_credentials_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_device_credentials_device_id_devices'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['revoked_by_id'], ['users.id'], name=op.f('fk_device_credentials_revoked_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_device_credentials'))
    )
    op.create_index('uq_device_credentials_active', 'device_credentials', ['device_id'], unique=True, postgresql_where=sa.text('revoked_at IS NULL'))
    op.create_table('device_events',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=True),
    sa.Column('device_uid', sa.String(length=64), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_device_events_device_id_devices'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_device_events'))
    )
    op.create_index('ix_device_events_device_time', 'device_events', ['device_id', 'occurred_at'], unique=False)
    op.create_index(op.f('ix_device_events_device_uid'), 'device_events', ['device_uid'], unique=False)
    op.create_table('device_status',
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('connectivity', sa.Enum('unknown', 'online', 'offline', name='connectivity', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('connectivity_changed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_reading_recorded_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_reading_received_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_sequence', sa.BigInteger(), nullable=True),
    sa.Column('last_temperature_c', sa.Float(), nullable=True),
    sa.Column('last_humidity_rh', sa.Float(), nullable=True),
    sa.Column('battery_percentage', sa.SmallInteger(), nullable=True),
    sa.Column('signal_strength_dbm', sa.SmallInteger(), nullable=True),
    sa.Column('door_open', sa.Boolean(), nullable=True),
    sa.Column('door_open_since', sa.DateTime(timezone=True), nullable=True),
    sa.Column('firmware_version', sa.String(length=60), nullable=True),
    sa.Column('retro_window_start', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retro_window_end', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retro_last_received_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_device_status_device_id_devices'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('device_id', name=op.f('pk_device_status'))
    )
    op.create_table('excursions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('area_id', sa.Integer(), nullable=True),
    sa.Column('site_id', sa.Integer(), nullable=True),
    sa.Column('metric', sa.Enum('temperature', 'humidity', name='excursion_metric', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('direction', sa.Enum('high', 'low', name='excursion_direction', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('profile_version_id', sa.Integer(), nullable=True),
    sa.Column('limit_value', sa.Float(), nullable=False),
    sa.Column('detection_mode', sa.Enum('real_time', 'retrospective', name='detection_mode', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('is_simulated', sa.Boolean(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('detected_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('condition_status', sa.Enum('active', 'recovered', name='condition_status', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('peak_value', sa.Float(), nullable=False),
    sa.Column('temperature_min_c', sa.Float(), nullable=True),
    sa.Column('temperature_max_c', sa.Float(), nullable=True),
    sa.Column('humidity_min_rh', sa.Float(), nullable=True),
    sa.Column('humidity_max_rh', sa.Float(), nullable=True),
    sa.Column('reading_count', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('open', 'acknowledged', 'under_investigation', 'resolved', 'closed', name='excursion_status', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('acknowledged_by_id', sa.Integer(), nullable=True),
    sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('acknowledgement_note', sa.Text(), nullable=True),
    sa.Column('root_cause', sa.Text(), nullable=True),
    sa.Column('investigation_notes', sa.Text(), nullable=True),
    sa.Column('investigated_by_id', sa.Integer(), nullable=True),
    sa.Column('investigated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_by_id', sa.Integer(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolution_summary', sa.Text(), nullable=True),
    sa.Column('quality_decision', sa.Enum('release_no_impact', 'release_with_justification', 'quarantine_pending_assessment', 'reject_and_destroy', 'no_product_affected', 'other', name='quality_decision', native_enum=False, create_constraint=True, length=40), nullable=True),
    sa.Column('quality_justification', sa.Text(), nullable=True),
    sa.Column('quality_reviewed_by_id', sa.Integer(), nullable=True),
    sa.Column('quality_reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closed_by_id', sa.Integer(), nullable=True),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closure_notes', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['acknowledged_by_id'], ['users.id'], name=op.f('fk_excursions_acknowledged_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['area_id'], ['monitored_areas.id'], name=op.f('fk_excursions_area_id_monitored_areas'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['closed_by_id'], ['users.id'], name=op.f('fk_excursions_closed_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_excursions_device_id_devices'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['investigated_by_id'], ['users.id'], name=op.f('fk_excursions_investigated_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['profile_version_id'], ['monitoring_profile_versions.id'], name=op.f('fk_excursions_profile_version_id_monitoring_profile_versions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['quality_reviewed_by_id'], ['users.id'], name=op.f('fk_excursions_quality_reviewed_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['resolved_by_id'], ['users.id'], name=op.f('fk_excursions_resolved_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['site_id'], ['sites.id'], name=op.f('fk_excursions_site_id_sites'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_excursions'))
    )
    op.create_index('ix_excursions_device_started', 'excursions', ['device_id', 'started_at'], unique=False)
    op.create_index('ix_excursions_status', 'excursions', ['status'], unique=False)
    op.create_table('sensor_readings',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('recorded_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('area_id', sa.Integer(), nullable=True),
    sa.Column('via_gateway_id', sa.Integer(), nullable=True),
    sa.Column('sequence', sa.BigInteger(), nullable=False),
    sa.Column('temperature_c', sa.Float(), nullable=True),
    sa.Column('humidity_rh', sa.Float(), nullable=True),
    sa.Column('battery_percentage', sa.SmallInteger(), nullable=True),
    sa.Column('signal_strength_dbm', sa.SmallInteger(), nullable=True),
    sa.Column('door_open', sa.Boolean(), nullable=True),
    sa.Column('is_simulated', sa.Boolean(), nullable=False),
    sa.Column('is_late', sa.Boolean(), nullable=False),
    sa.Column('is_out_of_order', sa.Boolean(), nullable=False),
    sa.Column('temperature_status', sa.Enum('normal', 'high', 'low', 'not_evaluated', name='temperature_status', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('humidity_status', sa.Enum('normal', 'high', 'low', 'not_evaluated', name='humidity_status', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('profile_version_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['area_id'], ['monitored_areas.id'], name=op.f('fk_sensor_readings_area_id_monitored_areas'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_sensor_readings_device_id_devices'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['profile_version_id'], ['monitoring_profile_versions.id'], name=op.f('fk_sensor_readings_profile_version_id_monitoring_profile_versions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['via_gateway_id'], ['devices.id'], name=op.f('fk_sensor_readings_via_gateway_id_devices'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', 'recorded_at', name=op.f('pk_sensor_readings')),
    sa.UniqueConstraint('device_id', 'sequence', 'recorded_at', name='uq_sensor_readings_identity')
    )
    op.create_index('ix_sensor_readings_area_time', 'sensor_readings', ['area_id', 'recorded_at'], unique=False)
    op.create_index('ix_sensor_readings_device_time', 'sensor_readings', ['device_id', 'recorded_at'], unique=False)
    op.create_table('alerts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=True),
    sa.Column('area_id', sa.Integer(), nullable=True),
    sa.Column('site_id', sa.Integer(), nullable=True),
    sa.Column('excursion_id', sa.Integer(), nullable=True),
    sa.Column('category', sa.Enum('temperature_high', 'temperature_low', 'humidity_high', 'humidity_low', 'sensor_offline', 'gateway_offline', 'low_battery', 'door_open', 'calibration_overdue', 'calibration_due', 'missing_readings', name='alert_category', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('severity', sa.Enum('info', 'warning', 'critical', name='alert_severity', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('status', sa.Enum('open', 'acknowledged', 'resolved', name='alert_status', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('is_simulated', sa.Boolean(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('measured_value', sa.Float(), nullable=True),
    sa.Column('threshold_value', sa.Float(), nullable=True),
    sa.Column('unit', sa.String(length=16), nullable=True),
    sa.Column('dedup_key', sa.String(length=160), nullable=False),
    sa.Column('detected_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('occurrence_count', sa.Integer(), nullable=False),
    sa.Column('cleared_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('acknowledged_by_id', sa.Integer(), nullable=True),
    sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('acknowledgement_note', sa.Text(), nullable=True),
    sa.Column('assigned_to_id', sa.Integer(), nullable=True),
    sa.Column('assigned_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_by_id', sa.Integer(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolution_notes', sa.Text(), nullable=True),
    sa.Column('escalation_level', sa.Integer(), nullable=False),
    sa.Column('escalated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['acknowledged_by_id'], ['users.id'], name=op.f('fk_alerts_acknowledged_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['area_id'], ['monitored_areas.id'], name=op.f('fk_alerts_area_id_monitored_areas'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['assigned_to_id'], ['users.id'], name=op.f('fk_alerts_assigned_to_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_alerts_device_id_devices'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['excursion_id'], ['excursions.id'], name=op.f('fk_alerts_excursion_id_excursions'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['resolved_by_id'], ['users.id'], name=op.f('fk_alerts_resolved_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['site_id'], ['sites.id'], name=op.f('fk_alerts_site_id_sites'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alerts'))
    )
    op.create_index('ix_alerts_device_detected', 'alerts', ['device_id', 'detected_at'], unique=False)
    op.create_index(op.f('ix_alerts_excursion_id'), 'alerts', ['excursion_id'], unique=False)
    op.create_index('ix_alerts_status_severity', 'alerts', ['status', 'severity'], unique=False)
    op.create_index('uq_alerts_open_dedup_key', 'alerts', ['dedup_key'], unique=True, postgresql_where=sa.text("status <> 'resolved'"))
    op.create_table('corrective_actions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('excursion_id', sa.Integer(), nullable=False),
    sa.Column('action_type', sa.Enum('immediate', 'corrective', 'preventive', name='action_type', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('assigned_to_id', sa.Integer(), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('status', sa.Enum('open', 'completed', 'cancelled', name='action_status', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_by_id', sa.Integer(), nullable=True),
    sa.Column('completion_notes', sa.Text(), nullable=True),
    sa.Column('created_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['assigned_to_id'], ['users.id'], name=op.f('fk_corrective_actions_assigned_to_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['completed_by_id'], ['users.id'], name=op.f('fk_corrective_actions_completed_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_corrective_actions_created_by_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['excursion_id'], ['excursions.id'], name=op.f('fk_corrective_actions_excursion_id_excursions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_corrective_actions'))
    )
    op.create_index(op.f('ix_corrective_actions_excursion_id'), 'corrective_actions', ['excursion_id'], unique=False)
    op.create_table('device_rule_states',
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('metric', sa.Enum('temperature', 'humidity', name='metric', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('state', sa.Enum('normal', 'pending', 'excursion', 'recovering', name='rule_state', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('direction', sa.Enum('high', 'low', name='direction', native_enum=False, create_constraint=True, length=40), nullable=True),
    sa.Column('violation_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('recovery_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('excursion_id', sa.Integer(), nullable=True),
    sa.Column('last_value', sa.Float(), nullable=True),
    sa.Column('last_evaluated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], name=op.f('fk_device_rule_states_device_id_devices'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['excursion_id'], ['excursions.id'], name=op.f('fk_device_rule_states_excursion_id_excursions'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('device_id', 'metric', name=op.f('pk_device_rule_states'))
    )
    op.create_table('notifications',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('alert_id', sa.Integer(), nullable=True),
    sa.Column('channel', sa.Enum('in_app', 'email', name='notification_channel', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('link', sa.String(length=300), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('delivery_status', sa.Enum('pending', 'sent', 'failed', 'skipped', name='delivery_status', native_enum=False, create_constraint=True, length=40), nullable=False),
    sa.Column('delivery_attempts', sa.Integer(), nullable=False),
    sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['alert_id'], ['alerts.id'], name=op.f('fk_notifications_alert_id_alerts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_notifications_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications'))
    )
    op.create_index('ix_notifications_delivery', 'notifications', ['channel', 'delivery_status'], unique=False)
    op.create_index('ix_notifications_user_read', 'notifications', ['user_id', 'read_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_notifications_user_read', table_name='notifications')
    op.drop_index('ix_notifications_delivery', table_name='notifications')
    op.drop_table('notifications')
    op.drop_table('device_rule_states')
    op.drop_index(op.f('ix_corrective_actions_excursion_id'), table_name='corrective_actions')
    op.drop_table('corrective_actions')
    op.drop_index('uq_alerts_open_dedup_key', table_name='alerts', postgresql_where=sa.text("status <> 'resolved'"))
    op.drop_index('ix_alerts_status_severity', table_name='alerts')
    op.drop_index(op.f('ix_alerts_excursion_id'), table_name='alerts')
    op.drop_index('ix_alerts_device_detected', table_name='alerts')
    op.drop_table('alerts')
    op.drop_index('ix_sensor_readings_device_time', table_name='sensor_readings')
    op.drop_index('ix_sensor_readings_area_time', table_name='sensor_readings')
    op.drop_table('sensor_readings')
    op.drop_index('ix_excursions_status', table_name='excursions')
    op.drop_index('ix_excursions_device_started', table_name='excursions')
    op.drop_table('excursions')
    op.drop_table('device_status')
    op.drop_index(op.f('ix_device_events_device_uid'), table_name='device_events')
    op.drop_index('ix_device_events_device_time', table_name='device_events')
    op.drop_table('device_events')
    op.drop_index('uq_device_credentials_active', table_name='device_credentials', postgresql_where=sa.text('revoked_at IS NULL'))
    op.drop_table('device_credentials')
    op.drop_index('ix_calibration_device_date', table_name='calibration_records')
    op.drop_table('calibration_records')
    op.drop_index('uq_profile_assignments_open_area', table_name='profile_assignments', postgresql_where=sa.text('effective_to IS NULL'))
    op.drop_index('ix_profile_assignments_area_effective', table_name='profile_assignments')
    op.drop_table('profile_assignments')
    op.drop_index(op.f('ix_devices_gateway_id'), table_name='devices')
    op.drop_index(op.f('ix_devices_area_id'), table_name='devices')
    op.drop_table('devices')
    op.drop_index('ix_profile_versions_effective', table_name='monitoring_profile_versions')
    op.drop_table('monitoring_profile_versions')
    op.drop_index(op.f('ix_monitored_areas_facility_id'), table_name='monitored_areas')
    op.drop_table('monitored_areas')
    op.drop_index(op.f('ix_user_sessions_user_id'), table_name='user_sessions')
    op.drop_table('user_sessions')
    op.drop_table('system_settings')
    op.drop_table('monitoring_profiles')
    op.drop_index(op.f('ix_facilities_site_id'), table_name='facilities')
    op.drop_table('facilities')
    op.drop_index('ix_audit_occurred_at', table_name='audit_events')
    op.drop_index(op.f('ix_audit_events_action'), table_name='audit_events')
    op.drop_index('ix_audit_entity', table_name='audit_events')
    op.drop_index('ix_audit_actor_user', table_name='audit_events')
    op.drop_table('audit_events')
    op.drop_index(op.f('ix_users_role_id'), table_name='users')
    op.drop_table('users')
    op.drop_table('sites')
    op.drop_table('role_permissions')
    op.drop_table('roles')
    op.drop_table('permissions')
    op.drop_table('organizations')
