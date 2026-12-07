
import { useState } from "react";

import {
  archiveAdminCity,
  createAdminCity,
  listAdminCities,
  updateAdminCity,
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
  name: "",
  state: "",
  district: "",
  latitude: "",
  longitude: "",
  is_active: true,
};

function getErrorMessage(error) {
  const responseData = error?.response?.data;

  if (!responseData) {
    return error?.message || "Something went wrong. Please try again.";
  }

  if (typeof responseData === "string") return responseData;

  return Object.entries(responseData)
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

function coordinate(value) {
  if (value === "" || value === null || value === undefined) {
    return null;
  }

  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

export default function AdminCities() {
  const [active, setActive] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  const [form, setForm] = useState(EMPTY_FORM);
  const [editingId, setEditingId] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState("");

  const list = useLoad(
    () =>
      listAdminCities({
        search: query,
        isActive: active === "" ? undefined : active === "true",
        page,
        pageSize: 20,
      }),
    [active, query, page],
  );

  const cities = list.data?.results || [];
  const total = list.data?.count || 0;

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
    setForm({ ...EMPTY_FORM });
    setActionError("");
    setShowForm(true);
  };

  const openEditForm = (city) => {
    setEditingId(city.id);
    setForm({
      name: city.name || "",
      state: city.state || "",
      district: city.district || "",
      latitude: city.latitude ?? "",
      longitude: city.longitude ?? "",
      is_active: city.is_active,
    });
    setActionError("");
    setShowForm(true);
  };

  const closeForm = () => {
    setShowForm(false);
    setEditingId(null);
    setForm({ ...EMPTY_FORM });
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

    if (!form.name.trim() || !form.state.trim()) {
      setActionError("City name and state are required.");
      return;
    }

    if (
      (form.latitude !== "" && !Number.isFinite(Number(form.latitude))) ||
      (form.longitude !== "" && !Number.isFinite(Number(form.longitude)))
    ) {
      setActionError("Latitude and longitude must be valid numbers.");
      return;
    }

    setSaving(true);
    setActionError("");

    const payload = {
      name: form.name.trim(),
      state: form.state.trim(),
      district: form.district.trim(),
      latitude: coordinate(form.latitude),
      longitude: coordinate(form.longitude),
      is_active: form.is_active,
    };

    try {
      if (editingId) {
        await updateAdminCity(editingId, payload);
      } else {
        await createAdminCity(payload);
      }

      closeForm();
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const handleArchive = async (city) => {
    const confirmed = window.confirm(
      `Archive "${city.name}"? Existing area and address records will be preserved.`,
    );

    if (!confirmed) return;

    setActionError("");

    try {
      await archiveAdminCity(city.id);
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    }
  };

  const handleReactivate = async (city) => {
    setActionError("");

    try {
      await updateAdminCity(city.id, { is_active: true });
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    }
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Cities</h1>
          <p className="muted">
            Manage the cities where Joli provides services.
          </p>
        </div>

        <Button onClick={openCreateForm}>Add City</Button>
      </div>

      <div className="tabs">
        {TABS.map(([value, label]) => (
          <button
            key={value || "all"}
            type="button"
            className={`tab ${active === value ? "tab--on" : ""}`}
            onClick={() => pickTab(value)}
          >
            {label}
          </button>
        ))}
      </div>

      <form className="filters" onSubmit={submitSearch}>
        <input
          className="input"
          type="search"
          placeholder="Search city, state or district..."
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />

        <Button type="submit">Search</Button>

        {query && (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setSearch("");
              setQuery("");
              setPage(1);
            }}
          >
            Clear
          </Button>
        )}
      </form>

      {actionError && (
        <ErrorMessage message={actionError} />
      )}

      {showForm && (
        <section className="panel">
          <h2>{editingId ? "Edit City" : "Add New City"}</h2>

          <form className="form" onSubmit={handleSubmit}>
            <div className="row">
              <label className="grow">
                City name *
                <input
                  className="input"
                  name="name"
                  value={form.name}
                  onChange={handleChange}
                  placeholder="e.g. Kozhikode"
                  required
                />
              </label>

              <label className="grow">
                State *
                <input
                  className="input"
                  name="state"
                  value={form.state}
                  onChange={handleChange}
                  placeholder="e.g. Kerala"
                  required
                />
              </label>
            </div>

            <label>
              District
              <input
                className="input"
                name="district"
                value={form.district}
                onChange={handleChange}
                placeholder="e.g. Kozhikode"
              />
            </label>

            <div className="row">
              <label className="grow">
                Latitude (optional)
                <input
                  className="input"
                  type="number"
                  step="any"
                  min="-90"
                  max="90"
                  name="latitude"
                  value={form.latitude}
                  onChange={handleChange}
                  placeholder="e.g. 11.2588"
                />
              </label>

              <label className="grow">
                Longitude (optional)
                <input
                  className="input"
                  type="number"
                  step="any"
                  min="-180"
                  max="180"
                  name="longitude"
                  value={form.longitude}
                  onChange={handleChange}
                  placeholder="e.g. 75.7804"
                />
              </label>
            </div>

            <label className="row">
              <input
                type="checkbox"
                name="is_active"
                checked={form.is_active}
                onChange={handleChange}
              />
              Active city
            </label>

            <div className="row">
              <Button type="submit" disabled={saving}>
                {saving
                  ? "Saving..."
                  : editingId
                    ? "Save Changes"
                    : "Create City"}
              </Button>

              <Button
                type="button"
                variant="ghost"
                onClick={closeForm}
                disabled={saving}
              >
                Cancel
              </Button>
            </div>
          </form>
        </section>
      )}

      <section className="panel">
        <div className="row">
          <h2 className="grow">City List</h2>
          <span className="muted">{total} cities</span>
        </div>

        {list.status === "loading" && <Spinner />}

        {list.status === "error" && (
          <ErrorMessage message="Could not load cities. Please refresh the page." />
        )}

        {list.status === "ready" && cities.length === 0 && (
          <div className="empty">
            No cities found. Add your first city to get started.
          </div>
        )}

        {list.status === "ready" && cities.length > 0 && (
          <>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>City</th>
                    <th>State</th>
                    <th>District</th>
                    <th>Coordinates</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>Actions</th>
                  </tr>
                </thead>

                <tbody>
                  {cities.map((city) => (
                    <tr key={city.id}>
                      <td>
                        <strong>{city.name}</strong>
                      </td>
                      <td>{city.state}</td>
                      <td>{city.district || "—"}</td>
                      <td>
                        {city.latitude != null && city.longitude != null
                          ? `${city.latitude}, ${city.longitude}`
                          : "—"}
                      </td>
                      <td>
                        <span
                          className={
                            city.is_active
                              ? "status status--success"
                              : "status status--muted"
                          }
                        >
                          {city.is_active ? "Active" : "Archived"}
                        </span>
                      </td>
                      <td>{formatDate(city.created_at)}</td>
                      <td>
                        <div className="row">
                          <Button
                            size="small"
                            variant="ghost"
                            onClick={() => openEditForm(city)}
                          >
                            Edit
                          </Button>

                          {city.is_active ? (
                            <Button
                              size="small"
                              variant="ghost"
                              onClick={() => handleArchive(city)}
                            >
                              Archive
                            </Button>
                          ) : (
                            <Button
                              size="small"
                              variant="ghost"
                              onClick={() => handleReactivate(city)}
                            >
                              Reactivate
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="pager">
              <Button
                size="small"
                variant="ghost"
                disabled={!list.data?.previous}
                onClick={() => setPage((current) => current - 1)}
              >
                Previous
              </Button>

              <span className="muted">Page {page}</span>

              <Button
                size="small"
                variant="ghost"
                disabled={!list.data?.next}
                onClick={() => setPage((current) => current + 1)}
              >
                Next
              </Button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
