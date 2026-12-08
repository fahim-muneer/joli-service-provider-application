export function normalizeIndianPhone(rawPhone) {
  let value = String(rawPhone ?? "").replace(/[\s\-().]/g, "");

  if (value.startsWith("+91")) {
    value = value.slice(3);
  } else if (value.startsWith("91") && value.length === 12) {
    value = value.slice(2);
  } else if (value.startsWith("0") && value.length === 11) {
    value = value.slice(1);
  }

  if (!/^[6-9]\d{9}$/.test(value)) {
    throw new Error("Enter a valid 10-digit Indian mobile number.");
  }

  return `+91${value}`;
}
