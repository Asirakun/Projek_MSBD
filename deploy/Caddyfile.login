{
	admin off
}

{$CROSSTICK_LOGIN_HOST} {$CROSSTICK_LOGIN_REDIRECT_FROM:} {
	@oldHost host {$CROSSTICK_LOGIN_LEGACY_MATCH:unused.invalid}
	@public path /login /auth/login /static/login.css /static/login.js /static/favicon.svg
	@credentials path /auth/login

	redir @oldHost https://{$CROSSTICK_LOGIN_HOST}{uri} temporary

	handle @public {
		request_body @credentials {
			max_size 4096
		}
		reverse_proxy api:8000 {
			header_up -Authorization
			header_up X-CrossTick-Client {remote_host}
		}
	}

	handle {
		header >Cache-Control "no-store"
		forward_auth api:8000 {
			uri /auth/session
			header_up -Authorization
			header_up -Connection
			header_up -Upgrade
		}
		reverse_proxy api:8000 {
			header_up -Authorization
		}
	}
}
