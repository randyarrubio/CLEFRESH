import { defineRailway, github, postgres, project, service, volume } from "railway/iac";

export default defineRailway(() => {
  const Postgres = postgres("Postgres", { region: "sfo" });
  Postgres.networking = { privateNetworkEndpoint: "postgres", tcpProxies: { "5432": {} } };
  const clefreshVolume = volume("clefresh-volume", { alerts: { usage: { "100": {}, "80": {}, "95": {} } }, allowOnlineResize: true, region: "sfo", sizeMB: 5000 });
  const postgresVolume = volume("postgres-volume", { alerts: { usage: { "100": {}, "80": {}, "95": {} } }, allowOnlineResize: true, region: "sfo", sizeMB: 500 });
  const CLEFRESH = service("CLEFRESH", {
    source: github("randyarrubio/CLEFRESH", { branch: "main", upstreamUrl: "https://github.com/randyarrubio/CLEFRESH" }),
    build: { buildEnvironment: "V3", builder: "RAILPACK" },
    start: "python manage.py createcachetable && python manage.py collectstatic --noinput && gunicorn clefresh.wsgi --bind 0.0.0.0:$PORT",
    preDeploy: "python manage.py migrate",
    replicas: { "sfo": 1 },
    networking: { privateNetworkEndpoint: "clefresh" },
    volumeMounts: { "/app/media": clefreshVolume },
  });

  return project("alluring-beauty", {
    variables: { managed: false },
    resources: [Postgres, CLEFRESH, clefreshVolume, postgresVolume],
  });
});
