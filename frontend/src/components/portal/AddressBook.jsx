import { useEffect, useState } from "react";
import { getCurrentCoordinates } from "../../utils/geolocation";
import {
  createAddress,
  deleteAddress,
  listAddresses,
  setDefaultAddress,
  updateAddress,
} from "../../api/addresses";
import { listAreas, listCities } from "../../api/catalog";
import Button from "../Button";
import ErrorMessage from "../ErrorMessage";
import Spinner from "../Spinner";
import { getErrorMessage } from "../../utils/errors";

const EMPTY_FORM = {
  label: "Home",
  address_line: "",
  landmark: "",
  area: "",
  latitude: null,
  longitude: null,
};
function asList(data) {
  return Array.isArray(data) ? data : data?.results ?? [];
}

export default function AddressBook() {
  const [addresses, setAddresses] = useState([]);
  const [cities, setCities] = useState([]);
  const [areas, setAreas] = useState([]);

  const [loading, setLoading] = useState(true);
  const [areasLoading, setAreasLoading] = useState(false);
  const [busy, setBusy] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [cityId, setCityId] = useState("");
  const visibleAreas = cityId ? areas : [];
  const [form, setForm] = useState(EMPTY_FORM);
  const [locating, setLocating] = useState(false);
  async function loadAddresses() {
    const data = await listAddresses();
    setAddresses(asList(data));
  }

  useEffect(() => {
    let cancelled = false;

    async function loadInitialData() {
      try {
        const [addressData, cityData] = await Promise.all([
          listAddresses(),
          listCities(),
        ]);

        if (cancelled) return;

        setAddresses(asList(addressData));
        setCities(asList(cityData));
      } catch (err) {
        if (!cancelled) setError(getErrorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    loadInitialData();

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    if (!cityId) {
      return undefined;
    }

    listAreas(cityId)
      .then((data) => {
        if (!cancelled) {
          setAreas(asList(data));
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setAreas([]);
          setError(getErrorMessage(err));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setAreasLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [cityId]);

  function resetForm() {
    setForm(EMPTY_FORM);
    setCityId("");
    setAreas([]);
    setAreasLoading(false);
    setEditingId(null);
    setShowForm(false);
  }

  function startAdding() {
    setError("");
    setSuccess("");
    setForm(EMPTY_FORM);
    setCityId("");
    setAreas([]);
    setAreasLoading(false);
    setEditingId(null);
    setShowForm(true);
  }

  function startEditing(address) {
    setError("");
    setSuccess("");

    setEditingId(address.id);

    setAreas([]);
    setAreasLoading(true);
    setCityId(String(address.city));
    setForm({
      label: address.label ?? "Home",
      address_line: address.address_line ?? "",
      landmark: address.landmark ?? "",
      area: String(address.area),
      latitude: address.latitude ?? null,
      longitude: address.longitude ?? null,
    });
    setShowForm(true);
  }

  function updateField(event) {
    const { name, value } = event.target;

    setForm((current) => ({
      ...current,
      [name]: value,
    }));
  }

async function handleCaptureLocation() {
  setError("");
  setSuccess("");
  setLocating(true);

  try {
    const coordinates = await getCurrentCoordinates();

    setForm((current) => ({
      ...current,
      ...coordinates,
    }));

    setSuccess("Current location captured successfully.");
  } catch (err) {
    setError(err.message);
  } finally {
    setLocating(false);
  }
}

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (!cityId) {
      setError("Please select a city.");
      return;
    }

    if (!form.area) {
      setError("Please select an area.");
      return;
    }

    if (form.address_line.trim().length < 5) {
      setError("Please enter an address with at least 5 characters.");
      return;
    }

    setBusy(true);

    try {
const payload = {
  label: form.label.trim() || "Home",
  address_line: form.address_line.trim(),
  landmark: form.landmark.trim(),
  area: Number(form.area),
  latitude: form.latitude ?? null,
  longitude: form.longitude ?? null,
};

      if (editingId) {
        await updateAddress(editingId, payload);
        setSuccess("Address updated successfully.");
      } else {
        await createAddress(payload);
        setSuccess("Address added successfully.");
      }

      await loadAddresses();
      resetForm();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSetDefault(addressId) {
    setError("");
    setSuccess("");
    setBusy(true);

    try {
      await setDefaultAddress(addressId);
      await loadAddresses();
      setSuccess("Default address updated.");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(address) {
    const confirmed = window.confirm(
      `Are you sure you want to remove your ${address.label} address?`,
    );

    if (!confirmed) return;

    setError("");
    setSuccess("");
    setBusy(true);

    try {
      await deleteAddress(address.id);
      await loadAddresses();
      setSuccess("Address removed successfully.");

      if (editingId === address.id) resetForm();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <section className="address-book-section">
        <Spinner label="Loading your saved addresses…" />
      </section>
    );
  }

  return (
    <section className="address-book-section">
      <div className="address-book-section__heading">
        <div>
          <h2>Saved addresses</h2>
          <p>
            Manage the addresses where you want Joli services.
          </p>
        </div>

        {!showForm && (
          <Button
            type="button"
            size="small"
            onClick={startAdding}
            disabled={addresses.length >= 10 || busy}
          >
            + Add address
          </Button>
        )}
      </div>

      {error && <ErrorMessage message={error} />}
      {success && (
        <p className="profile-success" role="status">
          {success}
        </p>
      )}

      {showForm && (
        <form className="address-book-form" onSubmit={handleSubmit}>
          <h3>{editingId ? "Edit address" : "Add a new address"}</h3>

          <label>
            Address label
            <input
              name="label"
              value={form.label}
              onChange={updateField}
              maxLength={30}
              placeholder="Home, Work, Other"
              required
            />
          </label>

          <label>
            Full address
            <textarea
              name="address_line"
              value={form.address_line}
              onChange={updateField}
              minLength={5}
              maxLength={255}
              rows={3}
              placeholder="House name, building, street and locality"
              required
            />
          </label>

          <label>
            Landmark (optional)
            <input
              name="landmark"
              value={form.landmark}
              onChange={updateField}
              maxLength={120}
              placeholder="Near a landmark"
            />
          </label>

          <label>
            City
            <select
              value={cityId}
              onChange={(event) => {
                const nextCityId = event.target.value;

setCityId(nextCityId);
setAreas([]);
setAreasLoading(Boolean(nextCityId));
setForm((current) => ({ ...current, area: "" }));
              }}
              required
            >
              <option value="">Select city</option>
              {cities.map((city) => (
                <option key={city.id} value={city.id}>
                  {city.name}
                </option>
              ))}
            </select>
          </label>

          <label>
            Area
            <select
              name="area"
              value={form.area}
              onChange={updateField}
              required
              disabled={!cityId || areasLoading || areas.length === 0}
            >
              <option value="">
                {areasLoading ? "Loading areas…" : "Select area"}
              </option>
              {visibleAreas.map((area) => (
                <option key={area.id} value={area.id}>
                  {area.name}
                  {area.pincode ? ` (${area.pincode})` : ""}
                </option>
              ))}
            </select>
          </label>
<div className="address-location-control">
  <Button
    type="button"
    size="small"
    variant="ghost"
    onClick={handleCaptureLocation}
    disabled={busy || locating}
  >
    {locating ? "Getting location…" : "Use my current location"}
  </Button>

  {form.latitude !== null && form.longitude !== null ? (
    <p className="profile-field-help" role="status">
      Location saved: {Number(form.latitude).toFixed(6)},{" "}
      {Number(form.longitude).toFixed(6)}
    </p>
  ) : (
    <p className="profile-field-help">
      Optional: capture your GPS location while you are at the service address.
    </p>
  )}
</div>
          {cityId && !areasLoading && areas.length === 0 && (
            <p className="profile-field-help">
              No active areas are available for this city.
            </p>
          )}

          <div className="address-book-form__actions">
            <Button type="submit" disabled={busy || areasLoading}>
              {busy ? "Saving…" : editingId ? "Save changes" : "Add address"}
            </Button>

            <Button
              type="button"
              variant="ghost"
              onClick={resetForm}
              disabled={busy}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      {addresses.length === 0 && !showForm ? (
        <div className="address-book-empty">
          <p>You haven't saved any addresses yet.</p>
          <Button type="button" size="small" onClick={startAdding}>
            Add your first address
          </Button>
        </div>
      ) : (
        <div className="address-book-list">
          {addresses.map((address) => (
            <article className="address-book-item" key={address.id}>
              <div className="address-book-item__top">
                <div>
                  <h3>{address.label}</h3>
                  {address.is_default && (
                    <span className="address-book-default">
                      Default address
                    </span>
                  )}
                </div>
              </div>

              <p>{address.address_line}</p>

              {address.landmark && (
                <p className="address-book-item__muted">
                  Landmark: {address.landmark}
                </p>
              )}

              <p className="address-book-item__muted">
                {address.area_name}, {address.city_name}
                {address.pincode ? ` - ${address.pincode}` : ""}
              </p>

              <div className="address-book-item__actions">
                {!address.is_default && (
                  <Button
                    type="button"
                    size="small"
                    variant="ghost"
                    onClick={() => handleSetDefault(address.id)}
                    disabled={busy}
                  >
                    Set as default
                  </Button>
                )}

                <Button
                  type="button"
                  size="small"
                  variant="ghost"
                  onClick={() => startEditing(address)}
                  disabled={busy}
                >
                  Edit
                </Button>

                <Button
                  type="button"
                  size="small"
                  variant="ghost"
                  onClick={() => handleDelete(address)}
                  disabled={busy}
                >
                  Remove
                </Button>
              </div>
            </article>
          ))}
        </div>
      )}

      {addresses.length >= 10 && (
        <p className="profile-field-help">
          You have reached the limit of 10 active saved addresses.
          Remove an address before adding another.
        </p>
      )}
    </section>
  );
}
