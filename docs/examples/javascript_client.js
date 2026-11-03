/**
 * AMYPO Institutional QA System - JavaScript / TypeScript Integration Client (Step E6).
 *
 * Compatible with Node.js 18+ and modern browser environments using native fetch.
 */

class AmypoQAClient {
  /**
   * @param {string} baseUrl - Base URL of the QA service (e.g. "http://127.0.0.1:8000")
   * @param {string|null} serviceToken - Optional service bearer token
   */
  constructor(baseUrl = "http://127.0.0.1:8000", serviceToken = null) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.serviceToken = serviceToken;
  }

  _headers(sessionId = null, requestId = null) {
    const headers = {
      "Content-Type": "application/json",
      "X-Request-ID": requestId || Math.random().toString(36).substring(2, 10),
    };
    if (sessionId) {
      headers["X-Session-Id"] = sessionId;
    }
    if (this.serviceToken) {
      headers["Authorization"] = `Bearer ${this.serviceToken}`;
    }
    return headers;
  }

  /**
   * Checks if the service is running.
   * @returns {Promise<Object>}
   */
  async checkLiveness() {
    const res = await fetch(`${this.baseUrl}/api/v1/health/liveness`);
    if (!res.ok) throw new Error(`Liveness failed: ${res.status}`);
    return await res.json();
  }

  /**
   * Performs deep readiness probe across Database, Vectorstore, and LLM.
   * @returns {Promise<Object>}
   */
  async checkReadiness() {
    const res = await fetch(`${this.baseUrl}/api/v1/health/readiness`);
    return {
      status: res.status,
      data: await res.json(),
    };
  }

  /**
   * Sends a question to the QA service.
   * @param {string} question - Question to answer
   * @param {Object} options - { userId, sessionId, requestId }
   * @returns {Promise<Object>} AskResponse { answer, sources, confidence, query_type }
   */
  async ask(question, { userId = null, sessionId = null, requestId = null } = {}) {
    const payload = {
      question: question,
      user_id: userId,
    };

    const res = await fetch(`${this.baseUrl}/api/v1/ask`, {
      method: "POST",
      headers: this._headers(sessionId, requestId),
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(`QA API Error (${res.status}): ${JSON.stringify(errBody)}`);
    }

    return await res.json();
  }

  /**
   * Submits user feedback for a query.
   * @param {string} requestId
   * @param {number} rating (1-5)
   * @param {string|null} feedbackText
   */
  async submitFeedback(requestId, rating, feedbackText = null) {
    const payload = {
      request_id: requestId,
      rating: rating,
      feedback_text: feedbackText,
    };

    const res = await fetch(`${this.baseUrl}/api/v1/feedback`, {
      method: "POST",
      headers: this._headers(),
      body: JSON.stringify(payload),
    });

    if (!res.ok) throw new Error(`Feedback error: ${res.status}`);
    return await res.json();
  }
}

// Example usage
async function runDemo() {
  const client = new AmypoQAClient("http://127.0.0.1:8000");

  console.log("Checking Service Liveness...");
  try {
    const liveness = await client.checkLiveness();
    console.log("Liveness OK:", liveness);
  } catch (err) {
    console.error("Service is offline:", err.message);
    return;
  }

  console.log("\nAsking In-Scope Attendance Question...");
  const docResult = await client.ask(
    "What is the minimum attendance required to appear for examinations?",
    { userId: "student_aarav" }
  );
  console.log("Answer:", docResult.answer);
  console.log("Confidence:", docResult.confidence);
  console.log("Sources:", docResult.sources.map(s => s.record_id));

  console.log("\nAsking Out-of-Scope Question...");
  const oosResult = await client.ask("Who won the cricket world cup?");
  console.log("Answer:", oosResult.answer);
  console.log("Confidence:", oosResult.confidence); // 0.0
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { AmypoQAClient };
}

// Uncomment to run in Node.js:
// runDemo().catch(console.error);
