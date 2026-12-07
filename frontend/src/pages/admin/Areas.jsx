
import { useState } from "react";

import {
  archiveAdminArea,
  createAdminArea,
  listAdminAreas,
  listAdminCities,
  updateAdminArea,
} from "../../api/admin";

import Button from "../../components/Button";
import ErrorMessage from "../../components/ErrorMessage";
import Spinner from "../../components/Spinner";
import { useLoad } from "../../hooks";
import { formatDate } from "../../utils/status";

const TABS = [
  ["", "All"],
  ["true", "Active"],
  ["false", "Archived"],
];

const EMPTY_FORM = {
  city: "",
  name: "",
  pincode: "",
  latitude: "",
  longitude: "",
  is_active: true,
};

function getErrorMessage(error) {
  const data = error?.response?.data;

  if (!data) {
    return error?.message || "Something went wrong. Please try again.";
  }

  if (typeof data === "string") return data;

  return Object.entries(data)
    .map(([field, messages]) => {
      const message = Array.isArray(messages)
        ? messages.join(" ")
        : typeof messages === "object"
          ? JSON.stringify(messages)
          : String(messages);

      return `${field}: ${message}`;
    })
    .join(" | ");
}

function getCityLabel(city) {
  return [city.name, city.district, city.state]
    .filter(Boolean)
    .join(", ");
}

export default function AdminAreas() {
  const [active, setActive] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [cityFilter, setCityFilter] = useState("");
  const [page, setPage] = useState(1);

  const [form, setForm] = useState(EMPTY_FORM);
  const [editingId, setEditingId] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState("");

  // Load cities for the filter and area form.
  const cities = useLoad(
    () => listAdminCities({ pageSize: 100 }),
    [],
  );

  const list = useLoad(
    () =>
      listAdminAreas({
        search: query,
        city: cityFilter || undefined,
        isActive: active === "" ? undefined : active === "true",
        page,
        pageSize: 20,
      }),
    [active, query, cityFilter, page],
  );

  const cityResults =
    cities.status === "ready"
      ? cities.data?.results || []
      : [];

  const areas =
    list.status === "ready"
      ? list.data?.results || []
      : [];

  const activeCities = cityResults.filter(
    (city) => city.is_active,
  );

  const availableCities = cityResults.filter(
    (city) =>
      city.is_active ||
      (editingId && String(city.id) === String(form.city)),
  );

  const pickTab = (value) => {
    setActive(value);
    setPage(1);
  };

  const submitSearch = (event) => {
    event.preventDefault();
    setQuery(search.trim());
    setPage(1);
  };

  const openCreateForm = () => {
    setEditingId(null);
    setForm({
      ...EMPTY_FORM,
      city: activeCities.length
        ? String(activeCities[0].id)
        : "",
    });
    setActionError("");
    setShowForm(true);
  };

  const openEditForm = (area) => {
    setEditingId(area.id);
    setForm({
      city: String(area.city),
      name: area.name || "",
      pincode: area.pincode || "",
      latitude: area.latitude ?? "",
      longitude: area.longitude ?? "",
      is_active: area.is_active,
    });
    setActionError("");
    setShowForm(true);
  };

  const closeForm = () => {
    setShowForm(false);
    setEditingId(null);
    setForm(EMPTY_FORM);
    setActionError("");
  };

  const handleChange = (event) => {
    const { name, value, type, checked } = event.target;

    setForm((current) => ({
      ...current,
      [name]: type === "checkbox" ? checked : value,
    }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();

    setSaving(true);
    setActionError("");

    const payload = {
      city: Number(form.city),
      name: form.name.trim(),
      pincode: form.pincode.trim(),
      latitude: form.latitude.trim() || null,
      longitude: form.longitude.trim() || null,
      is_active: form.is_active,
    };

    try {
      if (editingId) {
        await updateAdminArea(editingId, payload);
      } else {
        await createAdminArea(payload);
      }

      closeForm();
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const handleArchive = async (area) => {
    const confirmed = window.confirm(
      `Archive "${area.name}" (${area.pincode})? It will no longer be available for new address selections. Existing records will be preserved.`,
    );

    if (!confirmed) return;

    setActionError("");

    try {
      await archiveAdminArea(area.id);
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    }
  };

  const handleActivate = async (area) => {
    const confirmed = window.confirm(
      `Activate "${area.name}" (${area.pincode}) again?`,
    );

    if (!confirmed) return;

    setActionError("");

    try {
      await updateAdminArea(area.id, { is_active: true });
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    }
  };

  const pageSize = 20;
  const totalPages = Math.max(
    1,
    Math.ceil((list.data?.count || 0) / pageSize),
  );

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Area Management</h1>
          <p>
            {list.status === "ready"
              ? `${list.data.count} areas`
              : "Manage service areas and pincodes"}
          </p>
        </div>

        <Button
          size="small"
          onClick={openCreateForm}
          disabled={
            cities.status !== "ready" ||
            activeCities.length === 0
          }
        >
          Add Area
        </Button>
      </div>

      <div className="tabs" role="tablist">
        {TABS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={active === value}
            className={`tab ${active === value ? "tab--on" : ""}`}
            onClick={() => pickTab(value)}
          >
            {label}
          </button>
        ))}
      </div>

      <form className="filters row" onSubmit={submitSearch}>
        <label className="grow">
          Search areas
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search area name or pincode..."
          />
        </label>

        <label>
          City
          <select
            value={cityFilter}
            onChange={(event) => {
              setCityFilter(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All cities</option>
            {cityResults.map((city) => (
              <option key={city.id} value={city.id}>
                {getCityLabel(city)}
                {!city.is_active ? " (Inactive)" : ""}
              </option>
            ))}
          </select>
        </label>

        <Button type="submit" size="small">
          Search
        </Button>
      </form>

      {actionError && (
        <ErrorMessage message={actionError} />
      )}

      {showForm && (
        <form className="panel form" onSubmit={handleSubmit}>
          <h2>{editingId ? "Edit Area" : "Create Area"}</h2>

          {cities.status === "loading" && (
            <Spinner label="Loading cities..." />
          )}

          {cities.status === "error" && (
            <ErrorMessage
              message={cities.error}
              onRetry={cities.reload}
            />
          )}

          {cities.status === "ready" && (
            <>
              <label>
                City
                <select
                  name="city"
                  value={form.city}
                  onChange={handleChange}
                  required
                >
                  <option value="">Select a city</option>
                  {availableCities.map((city) => (
                    <option key={city.id} value={city.id}>
                      {getCityLabel(city)}
                      {!city.is_active ? " (Inactive)" : ""}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                Area name
                <input
                  name="name"
                  value={form.name}
                  onChange={handleChange}
                  placeholder="e.g. Mavoor Road"
                  maxLength={100}
                  required
                />
              </label>

              <label>
                Pincode
                <input
                  name="pincode"
                  value={form.pincode}
                  onChange={handleChange}
                  placeholder="6-digit pincode"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  required
                />
              </label>

              <div className="row">
                <label className="grow">
                  Latitude (optional)
                  <input
                    name="latitude"
                    type="number"
                    step="any"
                    min="-90"
                    max="90"
                    value={form.latitude}
                    onChange={handleChange}
                    placeholder="e.g. 11.2588"
                  />
                </label>

                <label className="grow">
                  Longitude (optional)
                  <input
                    name="longitude"
                    type="number"
                    step="any"
                    min="-180"
                    max="180"
                    value={form.longitude}
                    onChange={handleChange}
                    placeholder="e.g. 75.7804"
                  />
                </label>
              </div>

              <label className="inline-field">
                <input
                  type="checkbox"
                  name="is_active"
                  checked={form.is_active}
                  onChange={handleChange}
                />
                Active area
              </label>

              <div className="row">
                <Button
                  type="submit"
                  size="small"
                  disabled={saving || !form.city}
                >
                  {saving
                    ? "Saving..."
                    : editingId
                      ? "Save Changes"
                      : "Create Area"}
                </Button>

                <Button
                  type="button"
                  size="small"
                  variant="secondary"
                  onClick={closeForm}
                  disabled={saving}
                >
                  Cancel
                </Button>
              </div>
            </>
          )}
        </form>
      )}

      {list.status === "loading" && (
        <Spinner label="Loading areas..." />
      )}

      {list.status === "error" && (
        <ErrorMessage
          message={list.error}
          onRetry={list.reload}
        />
      )}

      {list.status === "ready" && (
        <>
          {areas.length === 0 ? (
            <div className="panel empty">
              <p>No areas found.</p>
              {query || cityFilter || active !== "" ? (
                <p>Try changing your search or filters.</p>
              ) : (
                <p>Add your first service area to get started.</p>
              )}
            </div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Area</th>
                    <th>City</th>
                    <th>Pincode</th>
                    <th>Coordinates</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>Actions</th>
                  </tr>
                </thead>

                <tbody>
                  {areas.map((area) => (
                    <tr key={area.id}>
                      <td>
                        <strong>{area.name}</strong>
                      </td>

                      <td>{area.city_name}</td>

                      <td>{area.pincode}</td>

                      <td>
                        {area.latitude != null &&
                        area.longitude != null
                          ? `${area.latitude}, ${area.longitude}`
                          : "—"}
                      </td>

                      <td>
                        <span
                          className={`status ${
                            area.is_active
                              ? "status--success"
                              : "status--muted"
                          }`}
                        >
                          {area.is_active ? "Active" : "Archived"}
                        </span>
                      </td>

                      <td>{formatDate(area.created_at)}</td>

                      <td>
                        <div className="row">
                          <button
                            type="button"
                            className="btn btn--small btn--ghost"
                            onClick={() => openEditForm(area)}
                          >
                            Edit
                          </button>

                          {area.is_active ? (
                            <button
                              type="button"
                              className="btn btn--small btn--ghost"
                              onClick={() => handleArchive(area)}
                            >
                              Archive
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="btn btn--small btn--ghost"
                              onClick={() => handleActivate(area)}
                            >
                              Activate
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {list.data.count > pageSize && (
            <div className="pager">
              <button
                type="button"
                className="btn btn--small btn--ghost"
                disabled={!list.data.previous || page <= 1}
                onClick={() => setPage((current) => current - 1)}
              >
                Previous
              </button>

              <span>
                Page {page} of {totalPages}
              </span>

              <button
                type="button"
                className="btn btn--small btn--ghost"
                disabled={!list.data.next}
                onClick={() => setPage((current) => current + 1)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}
