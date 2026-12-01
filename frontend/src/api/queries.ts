// TanStack Query hooks for every endpoint the UI reads or writes (design §12).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { POLL_MS, WORKING } from "@/config";
import { useActingUser } from "@/lib/acting-user";
import { api } from "./client";
import type {
  ActionResult,
  Audit,
  CaseDetail,
  CaseOrder,
  CoverageRow,
  DemoUser,
  FhirBundle,
  Health,
  LogLine,
  OutboxItem,
  QueueItem,
  Regimen,
  Scenario,
  SentPacket,
  SimulatedOrder,
} from "./types";

export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: () => api.get<Health>("/health") });
export const useUsers = () =>
  useQuery({ queryKey: ["users"], queryFn: () => api.get<DemoUser[]>("/users"), staleTime: Infinity });
export const useScenarios = () =>
  useQuery({
    queryKey: ["scenarios"],
    queryFn: () => api.get<Scenario[]>("/simulation/scenarios"),
    staleTime: Infinity,
  });
export const useRegimens = () =>
  useQuery({
    queryKey: ["regimens"],
    queryFn: () => api.get<Regimen[]>("/simulation/regimens"),
    staleTime: Infinity,
  });
export const useCoverage = () =>
  useQuery({ queryKey: ["coverage"], queryFn: () => api.get<CoverageRow[]>("/registry/coverage") });

export const useQueue = () =>
  useQuery({
    queryKey: ["cases"],
    queryFn: () => api.get<QueueItem[]>("/cases"),
    refetchInterval: (q) => (q.state.data?.some((c) => WORKING.has(c.status)) ? POLL_MS : false),
  });

export const useCase = (caseId: string) =>
  useQuery({
    queryKey: ["case", caseId],
    queryFn: () => api.get<CaseDetail>(`/cases/${encodeURIComponent(caseId)}`),
    refetchInterval: (q) => (q.state.data && WORKING.has(q.state.data.status) ? POLL_MS : false),
  });

/** `poll`: re-read while the case is working, so the progress panel sees each step as it's saved. */
export const useAudit = (caseId: string, { poll = false }: { poll?: boolean } = {}) =>
  useQuery({
    queryKey: ["case", caseId, "audit"],
    queryFn: () => api.get<Audit>(`/cases/${encodeURIComponent(caseId)}/audit`),
    refetchInterval: poll ? POLL_MS : false,
  });
export const useOutbox = (caseId: string) =>
  useQuery({
    queryKey: ["case", caseId, "outbox"],
    queryFn: () => api.get<OutboxItem[]>(`/cases/${encodeURIComponent(caseId)}/outbox`),
  });
export const useOrder = (caseId: string) =>
  useQuery({
    queryKey: ["case", caseId, "order"],
    queryFn: () => api.get<CaseOrder>(`/cases/${encodeURIComponent(caseId)}/order`),
  });
export const usePackets = (caseId: string) =>
  useQuery({
    queryKey: ["case", caseId, "packets"],
    queryFn: () => api.get<SentPacket[]>(`/cases/${encodeURIComponent(caseId)}/packets`),
  });
export const useChart = (caseId: string) =>
  useQuery({
    queryKey: ["case", caseId, "chart"],
    queryFn: () => api.get<FhirBundle>(`/cases/${encodeURIComponent(caseId)}/chart`),
  });
export const useLogs = (caseId: string) =>
  useQuery({
    queryKey: ["case", caseId, "logs"],
    queryFn: () => api.get<LogLine[]>(`/logs?case_id=${encodeURIComponent(caseId)}`),
  });

/** A write as the acting user; afterwards every case and queue view re-reads. */
function useWrite<TBody, TResult>(path: (body: TBody) => string, payload: (body: TBody) => unknown = () => ({})) {
  const { userId } = useActingUser();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: TBody) => api.post<TResult>(path(body), userId, payload(body)),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["case"] });
      void client.invalidateQueries({ queryKey: ["cases"] });
    },
  });
}

const casePath = (caseId: string, action: string) => `/cases/${encodeURIComponent(caseId)}/${action}`;

export const useConfirmNccn = (caseId: string) =>
  useWrite<number, ActionResult>(() => casePath(caseId, "nccn-confirmations"), (resultId) => ({ result_id: resultId }));
export const useApproveHandoff = (caseId: string) => useWrite<void, ActionResult>(() => casePath(caseId, "approve-handoff"));
export const useResubmit = (caseId: string) =>
  useWrite<string, ActionResult>(
    () => casePath(caseId, "resubmit"),
    (information) => ({ additional_information: information }),
  );
export const useSimulateDecision = (caseId: string) =>
  useWrite<"APPROVED" | "DENIED" | "PENDED", ActionResult>(
    () => casePath(caseId, "simulate-decision"),
    (decision) => ({ decision }),
  );
export const useDocsReceived = (caseId: string) => useWrite<void, ActionResult>(() => casePath(caseId, "docs-received"));
export const useResolve = (caseId: string) =>
  useWrite<{ to: "CHECKING" | "READY_FOR_REVIEW" | "NOT_MET"; reason: string }, ActionResult>(
    () => casePath(caseId, "resolve"),
    (body) => body,
  );
export const useSendDraft = () => useWrite<number, ActionResult>((id) => `/outbox/${id}/send`);

export const useSimulateOrder = () =>
  useWrite<{ scenario_id: string } | { patient_id: string; hcpcs: string[] }, SimulatedOrder>(
    () => "/simulation/ehr-order",
    (body) => body,
  );
export const useResendEvent = () =>
  useWrite<Record<string, unknown>, { case_id: string; duplicate: boolean }>(
    () => "/events/ehr-order",
    (event) => event,
  );
export const useRegimenChange = () =>
  useWrite<{ case_id: string; preset: string } | { case_id: string; hcpcs: string[] }, SimulatedOrder>(
    () => "/simulation/regimen-change",
    (body) => body,
  );
