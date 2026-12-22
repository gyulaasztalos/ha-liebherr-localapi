# Liebherr LocalAPI for Home Assistant

> **Unofficial integration.** Not affiliated with or endorsed by Liebherr. See the [disclaimer](#disclaimer).

Local polling integration for Liebherr Professional (commercial) fridges and
freezers with a **SmartModule**, using the appliance's own REST API (the
LocalAPI) on port 8080. No cloud, no SmartMonitoring licence.

Monitor temperature, humidity, door and alarm states (high/low temperature,
door open, power failure) for logging and alerts, and change the target
temperature, SuperCool / SuperFrost, eco mode and alarm settings from Home
Assistant, where the appliance's API allows it.

Developed against a BRPSvh 6501 (SmartModule firmware 3.2.4.0). Every change is
tested in CI against the Home Assistant release pinned in `requirements_test.txt`,
which Renovate keeps current; the oldest supported version is in `hacs.json`.

## Which appliances?

**Only Liebherr Professional appliances with a SmartModule.** The SmartModule is
built into Perfection models (designation ending in "h") and can be retrofitted to
Performance models (ending in "g").

This integration does **not** work with:

- **Consumer (household) Liebherr fridges and freezers.** Their SmartDevice has no
  LocalAPI.
- **The SmartDevice HomeAPI.** That is Liebherr's cloud API for consumer
  appliances, used by Home Assistant's built-in
  [Liebherr integration](https://www.home-assistant.io/integrations/liebherr). If
  your appliance works with the SmartDevice app, use that integration instead.

## Activate the LocalAPI (once)

1. On the appliance, switch Wi-Fi **on** (do a Wi-Fi reset if credentials are already set).
2. Join the appliance's access point (SSID and password are shown on its display).
3. Open `http://192.168.1.1:8080/onboarding/#/localapi` and activate the LocalAPI.
4. Configure Wi-Fi or switch back to LAN. The API is then on `http://<appliance-ip>:8080`.

The API has **no authentication**. Anyone who can reach port 8080 can change
the setpoint, so firewall it so only Home Assistant can reach it.

## Install

The integration is in the default catalog, so there is nothing to add first:

1. **Home Assistant 2026.11 and later:** *Settings → Marketplace*, search for
   **Liebherr LocalAPI** and install it. **Older versions:** the same search in
   HACS.
2. Restart Home Assistant.
3. *Settings → Devices & services → Add integration → Liebherr LocalAPI*, and enter
   the appliance's IP address.

[![Open your Home Assistant instance and show this repository.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=gyulaasztalos&repository=ha-liebherr-localapi&category=integration)

**Fallback:** if the search doesn't find it, use the button above to open the
repository directly. On HACS (before 2026.11) you can instead add
`https://github.com/gyulaasztalos/ha-liebherr-localapi` as a custom repository
(type *Integration*). Then install it and continue from step 2.

## What you get

One device per appliance. On multi-zone appliances each zone is a child device
of it (*Top zone*, *Bottom zone*). Requires Home Assistant 2026.9 or later.

Entities are created from the appliance's capability flags **and** the routes
its firmware actually serves (probed with `OPTIONS` at setup). A feature shows
up only when the API can read or change it. Reload the integration after a
firmware update to pick up new routes.

| Platform | Entities |
|---|---|
| sensor | temperature, humidity, high/low temperature alarm threshold and delay, failure codes |
| binary_sensor | door, cooling, manual defrost, door / high & low temperature / power-failure / emergency / failure alarms (with `confirmed` attribute); acoustic alarm, child lock, SuperCool and SuperFrost as read-only sensors where the appliance reports the state but cannot change it |
| number | target temperature, target humidity, temperature alarm repeat time, door alarm delay |
| switch | acoustic alarm, child lock, SuperCool, SuperFrost |
| select | eco mode, humidifier mode |
| button | confirm door / temperature / power-failure / emergency alarm; pressing one with no unconfirmed alarm does nothing |

*Door alarm delay* is write-only in the API. The entity shows the last value set
from Home Assistant and is unknown until set once.

Diagnostics (*device page → Download diagnostics*) dump the raw API documents
and the list of served routes.

## Limitations

This integration can only offer what the appliance's LocalAPI exposes. A feature
the appliance has, such as a button on its display, is not available in Home
Assistant unless the firmware serves it through an API endpoint. The capability
flags the appliance reports are not always complete either.

Which endpoints are served depends on the appliance model and the SmartModule
firmware version. A firmware update may add endpoints. Reload the integration
afterwards and any newly supported features appear automatically. The
diagnostics download lists the routes your appliance serves.

## Disclaimer

This is an **unofficial** integration, developed independently. It is not
affiliated with, endorsed by, sponsored by, or in any way officially connected
to Liebherr-International AG or any of its subsidiaries or affiliates. The name
"Liebherr" and related names, marks, and logos are trademarks of their
respective owners. They are used here only to identify compatible appliances.
The integration icon is original artwork, not a Liebherr logo.

The software is provided "as is", without warranty of any kind. Use it at your
own risk. The author accepts no liability for damage to appliances, spoiled
goods, failed temperature monitoring or alarms, or any other loss arising from
its use. Do not rely on it as your only means of temperature monitoring or
alarming, for example for HACCP or for medical or laboratory storage. See
[LICENSE](LICENSE) for the full terms.

## Development

The tests run against a fake appliance built from JSON captured on a real
BRPSvh 6501 (`tests/fixtures/`, serial numbers replaced), using Home Assistant's
own test harness:

```bash
pip install -r requirements_test.txt
# Then the dependency versions that Home Assistant release ships with, as CI does
pip install -r requirements_test.txt -c "$(python -c 'import homeassistant; print(homeassistant.__path__[0])')/package_constraints.txt"
pytest
```

`pytest-homeassistant-custom-component` pins the Home Assistant version; bump it
in `requirements_test.txt` to test against a newer release. CI runs Ruff and the
tests on every push.

## Releasing

Releases are automatic. When a merged pull request changes `custom_components/`,
`README.md` or `hacs.json`, the auto-release workflow waits for Validate and Tests
to pass on the merge, bumps the patch version in `manifest.json`, then tags and
publishes the release. The release notes list the commits since the previous
release. Pull requests that only touch CI or tests don't produce a release.

To release a minor or major version, set `version` in `manifest.json` by hand in
the pull request; the workflow releases that version instead of bumping.

Tags pushed by hand still work: the release workflow publishes them, and refuses
a tag that doesn't match `manifest.json`.

## License

[MIT](LICENSE)
