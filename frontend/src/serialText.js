/**
 * Turns the text the board prints over USB into readings. Same rules as
 * serial_bridge/serial_bridge.py: change both when the sketch prints something new.
 */
const number = (line, pattern) => {
  const match = line.match(pattern);
  return match ? parseFloat(match[1]) : undefined;
};

export function parseBlock(lines) {
  const reading = {};
  const put = (field, value) => { if (value !== undefined && !Number.isNaN(value)) reading[field] = value; };

  for (const line of lines) {
    if (line.startsWith('Temperature')) {
      put('temperature', number(line, /Temperature\s*:\s*([\d.]+)\s*C/));
      put('humidity', number(line, /Humidity\s*:\s*([\d.]+)\s*%/));
    } else if (line.startsWith('ENS160')) {
      put('aqi_uba', number(line, /AQI-UBA\s+(\d+)/));
      put('tvoc', number(line, /TVOC\s+([\d.]+)\s*ppb/));
      put('eco2', number(line, /eCO2?\s+([\d.]+)\s*ppm/i));
    } else if (line.startsWith('SGP40')) {
      put('voc_index', number(line, /VOC\s+Index\s+([\d.]+)/));
    } else if (/MQ-?135/.test(line)) {
      put('mq135_ppm', number(line, /([\d.]+)\s*ppm/));
    } else if (/^MQ-?2/.test(line)) {
      put('mq2_smoke_ppm', number(line, /Smoke\s+([\d.]+)\s*ppm/));
    } else if (/MQ-?7/.test(line)) {
      put('mq7_co_ppm', number(line, /([\d.]+)\s*ppm/));
    } else if (line.startsWith('HCHO')) {
      const micrograms = number(line, /([\d.]+)\s*ug\/m3/);
      const ppm = number(line, /([\d.]+)\s*ppm/);
      if (micrograms !== undefined) put('hcho', micrograms / 1000);
      else if (ppm !== undefined) put('hcho', ppm * 1.23);
    }
  }
  return Object.keys(reading).length ? reading : null;
}

/** Feed it text in pieces of any size. It calls onReading once per complete block. */
export function blockReader(onReading) {
  const decoder = new TextDecoder();
  let rest = '';
  let block = [];
  let started = false; // we usually join in the middle of a block, so skip that one

  function end() {
    const reading = started && parseBlock(block);
    started = true;
    block = [];
    if (reading) onReading(reading);
  }

  return (bytes) => {
    const lines = (rest + decoder.decode(bytes, { stream: true })).split('\n');
    rest = lines.pop().slice(-1000);
    for (const raw of lines) {
      const line = raw.trim();
      if (line.startsWith('---') || line.startsWith('===')) {
        if (block.length || !started) end();
      } else if (/^>>> ?AQI/.test(line)) {
        end();
      } else if (line) {
        block.push(line);
        if (block.length > 200) block = []; // not our sketch
      }
    }
  };
}
