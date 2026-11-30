// Audited runtime allowlist. Edge functions and database scripts require separate adapters.
export const applicationServices = new Set(['Local:container', 'AWS:ec2','AWS:lambda','AWS:ecs','AWS:eks','Azure:vm','Azure:functions','Azure:aks','Azure:containers','Azure:appservice','GCP:compute','GCP:run','GCP:functions','GCP:gke','GCP:appengine']);
export const canRunApplication = (service: string) => applicationServices.has(service);
