# Before deployment

Read [deployment](../../docs/deployment.md). Use the runtime image or a locked runtime install.
Check that only intended routes are public. Set production mode, real CORS origins, trusted
proxy addresses and deployment secrets. Run probes and one application request. Verify the
request ID, logs and graceful shutdown. Never migrate production from a development checkout.
