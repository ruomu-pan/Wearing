import { defineRailway, project, service, volume } from "railway/iac";
// This repository manages only its own resources in the environment. Other
// repositories export their own partial name.
// See https://docs.railway.com/infrastructure-as-code#multi-repo-projects
export const partial = "aiwardrobe-api";
export default defineRailway(() => {
  const uploads = volume("aiwardrobe-api-volume", {
    region: "sfo",
    sizeMB: 500,
  });
  const aiwardrobeApi = service("aiwardrobe-api", {
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    healthcheck: "/health",
    healthcheckTimeout: 600,
    replicas: { "sfo": 1 },
    volumeMounts: {
      "/data": uploads,
    },
  });

  return project("aiwardrobe", {
    variables: { managed: false },
    resources: [aiwardrobeApi, uploads],
  });
});
