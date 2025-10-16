# Human in Loop System with Complete State Management and Rollback

## 🌟 Problem Statement

Modern agent systems often require **human approvals or feedback** before executing critical actions—a purchase, a deployment, a message, or a contract.

These approval loops are often **asynchronous, multi-channel, and stateful**—yet most systems handle them as blocking calls or static forms.

Imagine you're building an **orchestration layer** where agents can pause, request human feedback, send **dynamic approval UIs**, and resume automatically once a response is received.

The orchestration must remain **event-driven, state-aware, and resilient** to failures or delays—even when approvals happen hours later or through different channels.

**How would you design such a system?**

---

## 📝 Requirements (Guidelines, not rules)

1.  Support some kind of **approve/disapprove/feedback mechanism** with flexible input capture.
2.  Think about a **configurable frontend structure** in terms of approvals.
3.  Keep it **event-driven**—actions and responses should flow **asynchronously**, not via direct calls.
4.  You'll need a **state mechanism** to track progress—but what's the right model? database? event log? hybrid?
5.  Maybe integrate with **Slack or Gmail** to send or receive approvals—or any other creative channel.
6.  Don't forget **retries, timeouts, or deadlines**—human latency is unpredictable.

---

## ⚖️ Evaluation Criteria

| CATEGORY | FOCUS | WEIGHT |
| :--- | :--- | :--- |
| **Architecture Thinking** | How elegant and scalable is your overall event-driven design? | 25% |
| **State Model Design** | How you manage workflow state, transitions, and recovery. | 20% |
| **Frontend Configurability** | Ingenuity in rendering dynamic UIs from minimal metadata or schemas. | 15% |
| **Resilience & Retry Logic** | Handling of failures, delays, and human timeouts. | 15% |
| **Integration Creativity** | Novel use of email, slack, or other human channels. | 15% |
| **Observability & Feedback Loop** | Can you trace what happened and why? | 10% |