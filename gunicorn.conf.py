# Listen only on localhost behind Nginx.
bind = "127.0.0.1:8001"

# Number of worker processes.
workers = 2

# Restart workers that remain silent for 30 seconds.
timeout = 30

# Write logs to standard output and standard error.
accesslog = "-"
errorlog = "-"

loglevel = "info"
