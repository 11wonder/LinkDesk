# Inside the dedicated HTTPS server block only. Keep ACME validation separate.
location / {
    proxy_pass http://127.0.0.1:18745;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 90s;
    proxy_send_timeout 90s;
    proxy_buffering off;
}
