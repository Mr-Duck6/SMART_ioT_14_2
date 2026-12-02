
const { rules, triggers, items } = require('openhab');

const rooms = [
  {
    name: 'Living Room',
    prediction: 'LivingRoom_Prediction',
    telemetry: 'LivingRoom_Telemetry',
    light: 'LivingRoom_Light'
  },
  {
    name: 'Bedroom',
    prediction: 'Bedroom_Prediction',
    telemetry: 'Bedroom_Telemetry',
    light: 'Bedroom_Light'
  },
  {
    name: 'Office',
    prediction: 'Office_Prediction',
    telemetry: 'Office_Telemetry',
    light: 'Office_Light'
  }
];

function updateLighting(room) {
  try {
    const predictionRaw =
      items.getItem(room.prediction).state.toString();

    const telemetryRaw =
      items.getItem(room.telemetry).state.toString();

    const prediction = JSON.parse(predictionRaw);
    const telemetry = JSON.parse(telemetryRaw);

    const probability = Number(prediction.probability);
    const uncertainty = Number(prediction.uncertainty);
    const illuminance = Number(telemetry.illuminance);

    if (
      !Number.isFinite(probability) ||
      !Number.isFinite(uncertainty) ||
      !Number.isFinite(illuminance)
    ) {
      console.warn(`${room.name}: invalid sensor or prediction data`);
      return;
    }

    const light = items.getItem(room.light);
    let brightness = 0;

    if (probability >= 0.70 && uncertainty <= 0.20) {
      if (illuminance < 100) {
        brightness = 80;
      } else if (illuminance < 250) {
        brightness = 60;
      } else if (illuminance < 400) {
        brightness = 30;
      }
    } else if (probability >= 0.50 && uncertainty <= 0.20) {
      if (illuminance < 100) {
        brightness = 40;
      } else if (illuminance < 250) {
        brightness = 25;
      } else if (illuminance < 400) {
        brightness = 10;
      }
    }

    if (Number(light.state) !== brightness) {
      light.sendCommand(String(brightness));
    }

    console.info(
      `${room.name}: light=${brightness}%, ` +
      `illuminance=${illuminance}, probability=${probability}`
    );

  } catch (error) {
    console.error(`${room.name}: lighting error: ${error}`);
  }
}

rules.JSRule({
  name: 'Daylight Harvesting Lighting Automation',
  description: 'Adjusts lighting using occupancy predictions and natural light',
  triggers: rooms.flatMap(room => [
    triggers.ItemStateUpdateTrigger(room.prediction),
    triggers.ItemStateUpdateTrigger(room.telemetry)
  ]),
  execute: () => {
    rooms.forEach(updateLighting);
  }
});
