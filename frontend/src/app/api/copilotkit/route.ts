/** CopilotKit API route - bridges frontend to the FastAPI backend.
 *
 * This route handler forwards CopilotKit requests to the Python
 * backend AG-UI endpoint running at localhost:8000.
 *
 * Both GET and POST are handled because the CopilotKit runtime
 * uses GET for info/discovery and POST for agent runs.
 */
import {
  CopilotRuntime,
  ExperimentalEmptyAdapter,
  copilotRuntimeNextJSAppRouterEndpoint,
} from "@copilotkit/runtime";
import { HttpAgent } from "@ag-ui/client";
import { NextRequest } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL || "http://localhost:8000";

// Use the empty adapter since we connect to agents via AG-UI
const serviceAdapter = new ExperimentalEmptyAdapter();

// Create the CopilotRuntime with AG-UI agent connections
const runtime = new CopilotRuntime({
  agents: {
    coding_agent: new HttpAgent({
      url: `${BACKEND_URL}/coding-agent`,
    }),
    workflow_agent: new HttpAgent({
      url: `${BACKEND_URL}/workflow-agent`,
    }),
  },
});

const { handleRequest } = copilotRuntimeNextJSAppRouterEndpoint({
  runtime,
  serviceAdapter,
  endpoint: "/api/copilotkit",
});

export const POST = async (req: NextRequest) => {
  return handleRequest(req);
};

export const GET = async (req: NextRequest) => {
  return handleRequest(req);
};
