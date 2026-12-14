import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  createAiConversation,
  getAiConversation,
  listAiConversations,
  sendAiMessage,
} from "../api/aiAssistant";
import BookingForm from "../components/BookingForm";
import Button from "../components/Button";
import Spinner from "../components/Spinner";
import "../styles/ai-assistant.css";

function getErrorMessage(error) {
  return (
    error?.response?.data?.detail ||
    error?.response?.data?.content ||
    error?.response?.data?.message ||
    "Something went wrong. Please try again."
  );
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";

  return date.toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function formatMoney(value) {
  if (value === null || value === undefined) return "Price not listed";

  const amount = Number(value);
  if (!Number.isFinite(amount)) return "Price not listed";

  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(amount);
}

function toDateTimeLocal(value) {
  if (!value) return "";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";

  const localDate = new Date(
    date.getTime() - date.getTimezoneOffset() * 60_000,
  );

  return localDate.toISOString().slice(0, 16);
}

function ProviderOffers({ message, onBook }) {
  const metadata = message.metadata || {};
  const service = metadata.service;
  const location = metadata.location;
  const scheduledAt = metadata.scheduled_at;
  const providers = Array.isArray(metadata.providers)
    ? metadata.providers
    : [];

  if (!providers.length) return null;

  const canBook =
    service?.id &&
    location?.city_id &&
    scheduledAt;

  return (
    <section className="ai-offers" aria-label="Available service providers">
      <div className="ai-offers__heading">
        <h3>Available providers</h3>
        {service?.name && <span>{service.name}</span>}
      </div>

      {location?.city && (
        <p className="ai-offers__context">
          {location.area ? `${location.area}, ` : ""}
          {location.city}
          {scheduledAt ? ` · ${formatDate(scheduledAt)}` : ""}
        </p>
      )}

      <div className="ai-offers__list">
        {providers.map((offer) => (
          <article className="ai-provider" key={offer.id}>
            <div className="ai-provider__details">
              <h4>{offer.display_name || "Joli service provider"}</h4>

              {offer.experience_years !== null &&
                offer.experience_years !== undefined && (
                  <p>
                    {offer.experience_years}{" "}
                    {Number(offer.experience_years) === 1
                      ? "year"
                      : "years"}{" "}
                    of experience
                  </p>
                )}

              {offer.bio && <p>{offer.bio}</p>}

              {offer.estimated_duration_minutes && (
                <p>
                  Estimated duration:{" "}
                  {offer.estimated_duration_minutes} minutes
                </p>
              )}

              <strong>{formatMoney(offer.price)}</strong>
            </div>

            <Button
              size="small"
              disabled={!canBook}
              onClick={() =>
                onBook({
                  service,
                  location,
                  scheduledAt,
                  offer,
                })
              }
            >
              Choose provider
            </Button>
          </article>
        ))}
      </div>

      {!canBook && (
        <p className="ai-muted">
          Complete the service, location, and appointment details before
          proceeding to booking.
        </p>
      )}
    </section>
  );
}

export default function AiAssistant() {
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [loadingConversations, setLoadingConversations] = useState(true);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [sending, setSending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [bookingSelection, setBookingSelection] = useState(null);

  const messageListRef = useRef(null);
  const composerRef = useRef(null);

  useEffect(() => {
    let active = true;

    async function loadConversations() {
      setLoadingConversations(true);
      setError("");

      try {
        const data = await listAiConversations();
        if (!active) return;

        const items = Array.isArray(data) ? data : data?.results || [];
        setConversations(items);

        if (items.length) {
          setActiveConversationId(items[0].id);
        }
      } catch (err) {
        if (active) setError(getErrorMessage(err));
      } finally {
        if (active) setLoadingConversations(false);
      }
    }

    loadConversations();

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!activeConversationId) {
      return undefined;
    }

    let active = true;

    async function loadMessages() {
      setLoadingMessages(true);
      setError("");

      try {
        const conversation = await getAiConversation(
          activeConversationId,
        );

        if (active) {
          setMessages(
            Array.isArray(conversation.messages)
              ? conversation.messages
              : [],
          );
        }
      } catch (err) {
        if (active) setError(getErrorMessage(err));
      } finally {
        if (active) setLoadingMessages(false);
      }
    }

    loadMessages();

    return () => {
      active = false;
    };
  }, [activeConversationId]);

  useEffect(() => {
    const element = messageListRef.current;
    if (element) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages, sending]);

  async function handleNewConversation() {
    setCreating(true);
    setError("");
    setBookingSelection(null);

    try {
      const conversation = await createAiConversation();

      setConversations((current) => [
        conversation,
        ...current.filter((item) => item.id !== conversation.id),
      ]);
      setActiveConversationId(conversation.id);
      setMessages([]);
      setDraft("");
      composerRef.current?.focus();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setCreating(false);
    }
  }

  async function handleSend(event) {
    event.preventDefault();

    const content = draft.trim();
    if (!content || sending) return;

    setError("");

    let conversationId = activeConversationId;

    try {
      if (!conversationId) {
        setCreating(true);
        const conversation = await createAiConversation();
        conversationId = conversation.id;

        setConversations((current) => [
          conversation,
          ...current.filter((item) => item.id !== conversation.id),
        ]);
        setActiveConversationId(conversationId);
        setMessages([]);
      }

      setDraft("");
      setSending(true);

      const result = await sendAiMessage(conversationId, content);

      setMessages((current) => [
        ...current,
        result.customer_message,
        result.assistant_message,
      ]);

      setConversations((current) => {
        const existing = current.find(
          (item) => item.id === conversationId,
        );

        const updated = {
          ...(existing || {}),
          id: conversationId,
          title: existing?.title === "New conversation"
            ? content.slice(0, 120)
            : existing?.title || content.slice(0, 120),
          updated_at: result.assistant_message.created_at,
        };

        return [
          updated,
          ...current.filter((item) => item.id !== conversationId),
        ];
      });
    } catch (err) {
      setDraft(content);
      setError(getErrorMessage(err));
    } finally {
      setSending(false);
      setCreating(false);
      composerRef.current?.focus();
    }
  }

  function handleSelectConversation(id) {
    if (sending || creating) return;
    setBookingSelection(null);
    setMessages([]);
    setActiveConversationId(id);
  }

  return (
    <main className="page ai-page">
      <header className="ai-page__header">
        <div>
          <p className="ai-eyebrow">JOLI CUSTOMER ASSISTANT</p>
          <h1>How can we help you?</h1>
          <p>
            Describe the service you need. Joli can help identify the
            service, understand your preferred location and time, and find
            available providers.
          </p>
        </div>

        <Button
          onClick={handleNewConversation}
          disabled={creating || sending}
        >
          {creating ? "Starting…" : "New conversation"}
        </Button>
      </header>

      <div className="ai-workspace">
        <aside className="ai-sidebar" aria-label="Conversation history">
          <div className="ai-sidebar__heading">
            <h2>Your conversations</h2>
          </div>

          {loadingConversations ? (
            <Spinner label="Loading conversations…" />
          ) : conversations.length ? (
            <ul className="ai-conversation-list">
              {conversations.map((conversation) => (
                <li key={conversation.id}>
                  <button
                    type="button"
                    className={
                      activeConversationId === conversation.id
                        ? "ai-conversation is-active"
                        : "ai-conversation"
                    }
                    onClick={() =>
                      handleSelectConversation(conversation.id)
                    }
                    disabled={sending || creating}
                  >
                    <span>{conversation.title || "New conversation"}</span>
                    <small>{formatDate(conversation.updated_at)}</small>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="ai-muted">
              Your conversations will appear here.
            </p>
          )}
        </aside>

        <section className="ai-chat" aria-label="AI booking conversation">
          <div className="ai-chat__topbar">
            <div>
              <h2>Joli Assistant</h2>
              <p>Service discovery and booking guidance</p>
            </div>
            <span className="ai-status">
              <span aria-hidden="true" />
              Ready to help
            </span>
          </div>

          <div className="ai-chat__messages" ref={messageListRef}>
            {!activeConversationId && !loadingConversations && (
              <div className="ai-welcome">
                <h3>Let's find the right service for you.</h3>
                <p>
                  Tell me what you need. For example, describe the work,
                  your city or area, and when you would like the service.
                </p>
                <div className="ai-suggestions">
                  <button
                    type="button"
                    onClick={() =>
                      setDraft("I need a home cleaning service.")
                    }
                  >
                    I need home cleaning
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setDraft("I need a plumber for a repair.")
                    }
                  >
                    I need a plumber
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setDraft("I need an electrician.")
                    }
                  >
                    I need an electrician
                  </button>
                </div>
              </div>
            )}

            {loadingMessages && (
              <Spinner label="Loading conversation…" />
            )}

            {!loadingMessages &&
              messages.map((message) => (
                <article
                  className={`ai-message ai-message--${message.role}`}
                  key={message.id}
                >
                  <div className="ai-message__label">
                    {message.role === "customer" ? "You" : "Joli Assistant"}
                  </div>
                  <p>{message.content}</p>

                  {message.role === "assistant" && (
                    <ProviderOffers
                      message={message}
                      onBook={setBookingSelection}
                    />
                  )}
                </article>
              ))}

            {sending && (
              <div className="ai-message ai-message--assistant">
                <div className="ai-message__label">Joli Assistant</div>
                <Spinner label="Thinking…" />
              </div>
            )}
          </div>

          {error && (
            <div className="ai-error" role="alert">
              {error}
            </div>
          )}

          <form className="ai-composer" onSubmit={handleSend}>
            <label className="visually-hidden" htmlFor="ai-message">
              Your message
            </label>
            <textarea
              id="ai-message"
              ref={composerRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Describe the service you need…"
              maxLength={4000}
              rows={2}
              disabled={sending || creating}
            />
            <div className="ai-composer__footer">
              <span>{draft.length}/4000</span>
              <Button
                type="submit"
                disabled={!draft.trim() || sending || creating}
              >
                {sending ? "Sending…" : "Send message"}
              </Button>
            </div>
          </form>

          <p className="ai-disclaimer">
            Provider availability and prices are based on Joli's current
            records. Your booking is not confirmed until you complete the
            existing booking process.
          </p>
        </section>
      </div>

      {bookingSelection && (
        <BookingForm
          service={bookingSelection.service}
          provider={bookingSelection.offer}
          cityId={bookingSelection.location.city_id}
          initialDateTime={toDateTimeLocal(
            bookingSelection.scheduledAt,
          )}
          onClose={() => setBookingSelection(null)}
        />
      )}

      <div className="ai-page__footer">
        <Link to="/services">Browse all services instead</Link>
      </div>
    </main>
  );
}
