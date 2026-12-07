export function getCurrentCoordinates() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Geolocation is not supported by this browser."));
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (position) => {
        const latitude = position.coords.latitude;
        const longitude = position.coords.longitude;

        if (
          !Number.isFinite(latitude) ||
          !Number.isFinite(longitude) ||
          latitude < -90 ||
          latitude > 90 ||
          longitude < -180 ||
          longitude > 180
        ) {
          reject(new Error("The browser returned invalid coordinates."));
          return;
        }

        resolve({ latitude, longitude });
      },
      (error) => {
        const messages = {
          1: "Location permission was denied. Please allow location access in your browser.",
          2: "Your current location could not be determined. Check your device's location settings.",
          3: "Location request timed out. Please try again.",
        };

        reject(
          new Error(
            messages[error.code] || "Unable to retrieve your current location.",
          ),
        );
      },
      {
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 60000,
      },
    );
  });
}