## 6 Deployment View

### 6.1 Demonstration environment

![Current deployment](./assets/deployment-local.svg)

A single development host runs four Docker Compose services. The browser loads the React application from Vite on port 5173. By default, Vite forwards same-origin requests under `/api/v1/` to FastAPI at `backend:8000`. FastAPI accesses PostgreSQL/PostGIS for spatial and operational records and SeaweedFS over its S3 interface for private photographs. Each store has a separate persistent volume. Of the two application services, only the backend needs database and object-store credentials. The storage services also have their own authentication configuration.

The browser independently requests CARTO tiles when configured. Remote screening adds an optional outbound HTTPS connection from FastAPI to the configured AI provider. A human inspector retains decision authority. Arrows show request direction. Published development ports are shown for completeness and should remain behind a host firewall.

For a temporary no-hosting-fee demonstration, a [Cloudflare Quick Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) can forward to a locally staged frontend. Keep the host online, allow only the assigned hostname and update CARTO origin restrictions. Use demo data only. The temporary URL, 200 concurrent request limit and lack of an uptime guarantee preclude treating this as production hosting.

### 6.2 Proposed hosted deployment

![Proposed deployment](./assets/deployment-proposed.svg)

A DigitalOcean Basic Droplet in [Bangalore (BLR1)](https://docs.digitalocean.com/platform/regional-availability/) can run all four containers on Ubuntu x86-64. Start with [2 vCPUs, 4 GiB RAM and 80 GiB disk](https://www.digitalocean.com/pricing/droplets) for a small pilot. This is an unbenchmarked sizing proposal. All services share one failure domain.

Before deployment, create a production Compose configuration using infrastructure/docker/frontend.prod.Dockerfile. Configure TLS and certificate renewal at Nginx, which currently listens on port 80. Publish only HTTPS for application traffic. Restrict administrative access and remove development bind mounts, reload flags and all backend and storage port publications. Supply public Vite configuration at build time, restrict the CARTO key to the deployed origin and keep service secrets out of the browser bundle. Verify upload limits and proxy timeouts against the backend. Run migrations, test role access and evidence retrieval, monitor disk growth and verify off-host restoration of both volumes before using real evidence.
