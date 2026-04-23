# Konfiguracja Meshtastic dla wezla "Bielik" (COM6)
param([string]$Port=$env:BIELIK_SERIAL_PORT)
$ErrorActionPreference = "Continue"

if (-not $Port) {
    $Port = "COM5"
}

$OwnerLong = if ($env:BIELIK_BOT_LONG_NAME) { $env:BIELIK_BOT_LONG_NAME } else { "🦅 Bielik" }
$OwnerShort = if ($env:BIELIK_BOT_SHORT_NAME) { $env:BIELIK_BOT_SHORT_NAME } else { "Biel" }
$ChannelName = if ($env:BIELIK_MENTION_CHANNEL_NAME) { $env:BIELIK_MENTION_CHANNEL_NAME } else { "MediumFast" }

Write-Host "== Ustawienia wlasciciela =="
meshtastic --port $Port --set-owner $OwnerLong --set-owner-short $OwnerShort

Write-Host "== LoRa: EU_868 + MEDIUM_FAST =="
meshtastic --port $Port `
    --set lora.region EU_868 `
    --set lora.modem_preset MEDIUM_FAST `
    --set lora.use_preset true `
    --set lora.tx_enabled true `
    --set lora.hop_limit 3 `
    --set lora.ok_to_mqtt true

Write-Host "== Kanal 0 -> MediumFast, uplink on, downlink off =="
meshtastic --port $Port `
    --ch-index 0 `
    --ch-set name $ChannelName `
    --ch-set psk default `
    --ch-set uplink_enabled true `
    --ch-set downlink_enabled false

Write-Host "== MQTT LoraNet =="
meshtastic --port $Port `
    --set mqtt.enabled true `
    --set mqtt.address loranet.pl `
    --set mqtt.username "" `
    --set mqtt.password "" `
    --set mqtt.root msh/PL `
    --set mqtt.encryption_enabled true `
    --set mqtt.json_enabled false `
    --set mqtt.tls_enabled false `
    --set mqtt.map_reporting_enabled false `
    --set mqtt.proxy_to_client_enabled false

Write-Host "== Node info 3h, minimalny ruch =="
meshtastic --port $Port `
    --set device.node_info_broadcast_secs 10800 `
    --set device.role CLIENT `
    --set device.serial_enabled false

Write-Host "== Telemetria wylaczona =="
meshtastic --port $Port `
    --set telemetry.device_update_interval 4294967295 `
    --set telemetry.environment_update_interval 4294967295 `
    --set telemetry.environment_measurement_enabled false `
    --set telemetry.environment_screen_enabled false `
    --set telemetry.power_measurement_enabled false `
    --set telemetry.power_update_interval 4294967295 `
    --set telemetry.power_screen_enabled false `
    --set telemetry.air_quality_enabled false `
    --set telemetry.air_quality_interval 4294967295

Write-Host "== Pozycja: GPS off =="
meshtastic --port $Port `
    --set position.gps_mode DISABLED `
    --set position.position_broadcast_secs 4294967295 `
    --set position.position_broadcast_smart_enabled false

Write-Host "== Neighbor / StoreForward / RangeTest / Detection off =="
meshtastic --port $Port `
    --set neighbor_info.enabled false `
    --set store_forward.enabled false `
    --set range_test.enabled false `
    --set detection_sensor.enabled false

Write-Host "== Info po konfiguracji =="
meshtastic --port $Port --info 2>&1 | Select-Object -First 80
