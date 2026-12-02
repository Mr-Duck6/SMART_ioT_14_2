const { rules, triggers, items } = require('openhab');

const rooms = [
  {
    name: 'Living Room',
    prediction: 'LivingRoom_Prediction',
    hvac: 'LivingRoom_HVAC',
    setpoint: 'LivingRoom_Setpoint'
  },
  {
    name: 'Bedroom',
    prediction: 'Bedroom_Prediction',
    hvac: 'Bedroom_HVAC',
    setpoint: 'Bedroom_Setpoint'
  },
  {
    name: 'Office',
    prediction: 'Office_Prediction',
    hvac: 'Office_HVAC',
    setpoint: 'Office_Setpoint'
  }
];

function optimizeComfort(room) {
  try {
    const raw = items.getItem(room.prediction).state.toString();
    const prediction = JSON.parse(raw);

    const probability = Number(prediction.probability);
    const uncertainty = Number(prediction.uncertainty);

    if (!Number.isFinite(probability) ||
        !Number.isFinite(uncertainty)) {
      console.warn(`${room.name}: invalid prediction`);
      return;
    }

    const hvac = items.getItem(room.hvac);
    const setpoint = items.getItem(room.setpoint);

    if (probability >= 0.70 && uncertainty <= 0.20) {
      setpoint.sendCommand('21');

      if (hvac.state.toString() !== 'ON') {
        hvac.sendCommand('ON');
      }

      console.info(`${room.name}: comfort mode, 21 C`);

    } else if (probability < 0.50 || uncertainty > 0.20) {
      setpoint.sendCommand('18');

      if (hvac.state.toString() !== 'OFF') {
        hvac.sendCommand('OFF');
      }

      console.info(`${room.name}: energy-saving mode, 18 C`);

    } else {
      console.info(`${room.name}: maintaining previous mode`);
    }

  } catch (error) {
    console.error(`${room.name}: comfort error: ${error}`);
  }
}

rules.JSRule({
  name: 'Occupancy Comfort Optimization',
  description: 'Adapts HVAC setpoints to predicted occupancy',
  triggers: rooms.map(room =>
    triggers.ItemStateUpdateTrigger(room.prediction)
  ),
  execute: () => {
    rooms.forEach(optimizeComfort);
  }
});
