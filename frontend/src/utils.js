export function formatDate(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString("pl-PL");
}

export function formatNumber(value, digits) {
  if (value === null || value === undefined) return "brak";
  if (typeof value !== "number") return String(value);
  return value.toFixed(digits === undefined ? 2 : digits);
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  const min = Math.floor(seconds / 60);
  const sec = Math.round(seconds % 60);
  return min + " min " + sec + " s";
}

export function valueAtTime(times, values, t) {
  if (times.length === 0) return null;
  let low = 0;
  let high = times.length - 1;
  while (high - low > 1) {
    const mid = Math.floor((low + high) / 2);
    if (times[mid] < t) low = mid;
    else high = mid;
  }
  const best = Math.abs(times[low] - t) <= Math.abs(times[high] - t) ? low : high;
  return values[best];
}

export function stats(numbers) {
  if (!numbers || numbers.length === 0) return null;
  let min = numbers[0];
  let max = numbers[0];
  let sum = 0;
  for (let i = 0; i < numbers.length; i++) {
    if (numbers[i] < min) min = numbers[i];
    if (numbers[i] > max) max = numbers[i];
    sum += numbers[i];
  }
  return { min: min, max: max, mean: sum / numbers.length, count: numbers.length };
}
