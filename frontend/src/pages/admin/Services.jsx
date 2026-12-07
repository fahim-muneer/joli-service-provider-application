import { useState } from "react";

import {
  archiveAdminService,
  createAdminService,
  listAdminCategories,
  listAdminServices,
  updateAdminService,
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
  category: "",
  name: "",
  description: "",
  base_price: "",
  pricing_type: "fixed",
  estimated_duration_minutes: 60,
  is_active: true,
};

function money(value) {
  const amount = Number(value);

  if (!Number.isFinite(amount)) return "—";

  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(amount);
}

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

export default function AdminServices() {
  const [active, setActive] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [page, setPage] = useState(1);

  const [form, setForm] = useState(EMPTY_FORM);
  const [editingId, setEditingId] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState("");

  const categories = useLoad(
    () => listAdminCategories({ pageSize: 100 }),
    [],
  );

  const list = useLoad(
    () =>
      listAdminServices({
        search: query,
        category: categoryFilter || undefined,
        isActive: active === "" ? undefined : active === "true",
        page,
        pageSize: 20,
      }),
    [active, query, categoryFilter, page],
  );

  const categoryResults =
    categories.status === "ready"
      ? categories.data?.results || []
      : [];

  // Keep the existing category available when editing a service whose
  // category has since been archived. New services can use active categories only.
  const availableCategories = categoryResults.filter(
    (category) =>
      category.is_active ||
      (editingId && String(category.id) === String(form.category)),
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
    const firstActiveCategory = categoryResults.find(
      (category) => category.is_active,
    );

    setEditingId(null);
    setForm({
      ...EMPTY_FORM,
      category: firstActiveCategory
        ? String(firstActiveCategory.id)
        : "",
    });
    setActionError("");
    setShowForm(true);
  };

  const openEditForm = (service) => {
    setEditingId(service.id);
    setForm({
      category: String(service.category),
      name: service.name || "",
      description: service.description || "",
      base_price: String(service.base_price ?? ""),
      pricing_type: service.pricing_type || "fixed",
      estimated_duration_minutes:
        service.estimated_duration_minutes ?? 60,
      is_active: service.is_active,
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
      [name]:
        type === "checkbox"
          ? checked
          : name === "estimated_duration_minutes"
            ? value === ""
              ? ""
              : Number(value)
            : value,
    }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();

    setSaving(true);
    setActionError("");

    const payload = {
      category: Number(form.category),
      name: form.name.trim(),
      description: form.description.trim(),
      base_price: form.base_price,
      pricing_type: form.pricing_type,
      estimated_duration_minutes: Number(
        form.estimated_duration_minutes,
      ),
      is_active: form.is_active,
    };

    try {
      if (editingId) {
        await updateAdminService(editingId, payload);
      } else {
        await createAdminService(payload);
      }

      closeForm();
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const handleArchive = async (service) => {
    const confirmed = window.confirm(
      `Archive "${service.name}"? It will no longer be available for new bookings.`,
    );

    if (!confirmed) return;

    setActionError("");

    try {
      await archiveAdminService(service.id);
      list.reload();
    } catch (error) {
      setActionError(getErrorMessage(error));
    }
  };

  const services =
    list.status === "ready" ? list.data?.results || [] : [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Services</h1>
          <p>
            {list.status === "ready"
              ? `${list.data.count} services`
              : "Manage your service catalogue"}
          </p>
        </div>

        <Button
          size="small"
          onClick={openCreateForm}
          disabled={categories.status !== "ready"}
        >
          Add Service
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
          Search services
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search by service name or description..."
          />
        </label>

        <label>
          Category
          <select
            value={categoryFilter}
            onChange={(event) => {
              setCategoryFilter(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All categories</option>
            {categoryResults.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
        </label>

        <Button type="submit" size="small">
          Search
        </Button>
      </form>

      {showForm && (
        <form className="panel form" onSubmit={handleSubmit}>
          <h2>{editingId ? "Edit Service" : "Create Service"}</h2>

          {actionError && <ErrorMessage message={actionError} />}

          {categories.status === "loading" && (
            <Spinner label="Loading categories..." />
          )}

          {categories.status === "error" && (
            <ErrorMessage
              message={categories.error}
              onRetry={categories.reload}
            />
          )}

          {categories.status === "ready" &&
            availableCategories.length === 0 && (
              <div>
                <p>
                  No active categories are available. Create or activate a
                  category before adding a service.
                </p>
                <Button to="/admin/categories" variant="ghost" size="small">
                  Manage Categories
                </Button>
              </div>
            )}

          <label>
            Category *
            <select
              name="category"
              value={form.category}
              onChange={handleChange}
              required
              disabled={categories.status !== "ready"}
            >
              <option value="">Select a category</option>
              {availableCategories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                  {!category.is_active ? " (Archived)" : ""}
                </option>
              ))}
            </select>
          </label>

          <label>
            Service name *
            <input
              name="name"
              value={form.name}
              onChange={handleChange}
              maxLength={120}
              required
              placeholder="Example: AC Repair"
            />
          </label>

          <label>
            Description
            <textarea
              name="description"
              value={form.description}
              onChange={handleChange}
              rows={4}
              placeholder="Describe what this service includes..."
            />
          </label>

          <label>
            Base price (INR) *
            <input
              name="base_price"
              type="number"
              min="0"
              step="0.01"
              value={form.base_price}
              onChange={handleChange}
              required
            />
          </label>

          <label>
            Pricing type *
            <select
              name="pricing_type"
              value={form.pricing_type}
              onChange={handleChange}
              required
            >
              <option value="fixed">Fixed price</option>
              <option value="hourly">Hourly</option>
              <option value="inspection">Inspection</option>
            </select>
          </label>

          <label>
            Estimated duration (minutes) *
            <input
              name="estimated_duration_minutes"
              type="number"
              min="1"
              step="1"
              value={form.estimated_duration_minutes}
              onChange={handleChange}
              required
            />
          </label>

          <label>
            <input
              name="is_active"
              type="checkbox"
              checked={form.is_active}
              onChange={handleChange}
            />
            Active service
          </label>

          <div className="row">
            <Button
              type="submit"
              size="small"
              disabled={
                saving ||
                categories.status !== "ready" ||
                availableCategories.length === 0
              }
            >
              {saving
                ? "Saving..."
                : editingId
                  ? "Save Changes"
                  : "Create Service"}
            </Button>

            <Button
              type="button"
              variant="ghost"
              size="small"
              onClick={closeForm}
              disabled={saving}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      {actionError && !showForm && (
        <ErrorMessage message={actionError} />
      )}

      {list.status === "loading" && (
        <Spinner label="Loading services..." />
      )}

      {list.status === "error" && (
        <ErrorMessage message={list.error} onRetry={list.reload} />
      )}

      {list.status === "ready" && services.length === 0 && (
        <p className="empty">No services found.</p>
      )}

      {list.status === "ready" && services.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Service</th>
                <th>Category</th>
                <th>Base price</th>
                <th>Pricing</th>
                <th>Duration</th>
                <th>Status</th>
                <th>Created</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {services.map((service) => (
                <tr key={service.id}>
                  <td>
                    <strong>{service.name}</strong>
                    {service.description && (
                      <small
                        className="muted"
                        style={{ display: "block" }}
                      >
                        {service.description}
                      </small>
                    )}
                  </td>

                  <td>{service.category_name || "—"}</td>

                  <td>{money(service.base_price)}</td>

                  <td>
                    {service.pricing_type === "fixed"
                      ? "Fixed"
                      : service.pricing_type === "hourly"
                        ? "Hourly"
                        : "Inspection"}
                  </td>

                  <td>{service.estimated_duration_minutes} min</td>

                  <td>
                    <span
                      className={`status ${
                        service.is_active
                          ? "status--approved"
                          : "status--rejected"
                      }`}
                    >
                      {service.is_active ? "Active" : "Archived"}
                    </span>
                  </td>

                  <td>{formatDate(service.created_at)}</td>

                  <td>
                    <div className="row">
                      <button
                        type="button"
                        className="btn btn--ghost btn--small"
                        onClick={() => openEditForm(service)}
                      >
                        Edit
                      </button>

                      {service.is_active && (
                        <button
                          type="button"
                          className="btn btn--ghost btn--small"
                          onClick={() => handleArchive(service)}
                        >
                          Archive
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

      {list.status === "ready" &&
        (list.data.previous || list.data.next) && (
          <div className="pager">
            <Button
              variant="ghost"
              size="small"
              disabled={!list.data.previous}
              onClick={() => setPage((current) => current - 1)}
            >
              Previous
            </Button>

            <span>
              Page {page} · {list.data.count} services
            </span>

            <Button
              variant="ghost"
              size="small"
              disabled={!list.data.next}
              onClick={() => setPage((current) => current + 1)}
            >
              Next
            </Button>
          </div>
        )}
    </>
  );
}