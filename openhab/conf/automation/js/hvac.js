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

function updateHVAC(room) {
  try {
    const raw = items.getItem(room.prediction).state.toString();
    const prediction = JSON.parse(raw);

    const probability = Number(prediction.probability);
    const uncertainty = Number(prediction.uncertainty);

    if (!Number.isFinite(probability) ||
        !Number.isFinite(uncertainty)) {
      console.warn(`${room.name}: invalid prediction data`);
      return;
    }

    const hvac = items.getItem(room.hvac);
    const setpoint = items.getItem(room.setpoint);

    if (probability >= 0.70 && uncertainty <= 0.20) {
      if (hvac.state.toString() !== 'ON') {
        hvac.sendCommand('ON');
      }

      if (setpoint.state.toString() !== '21') {
        setpoint.sendCommand('21');
      }

      console.info(
        `${room.name}: HVAC ON, probability=${probability}`
      );
    } else {
      if (hvac.state.toString() !== 'OFF') {
        hvac.sendCommand('OFF');
      }

      console.info(
        `${room.name}: HVAC OFF, probability=${probability}`
      );
    }
  } catch (error) {
    console.error(`${room.name}: HVAC rule error: ${error}`);
  }
}

rules.JSRule({
  name: 'Occupancy HVAC Pre-conditioning',
  description: 'Controls virtual HVAC using occupancy predictions',
  triggers: rooms.map(room =>
    triggers.ItemStateUpdateTrigger(room.prediction)
  ),
  execute: () => {
    rooms.forEach(updateHVAC);
  }
});
