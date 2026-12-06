FROM eclipse-mosquitto:2
COPY mosquitto.conf /mosquitto/config/mosquitto.conf
COPY entrypoint.sh /usr/local/bin/coldchain-entrypoint.sh
ENTRYPOINT ["/usr/local/bin/coldchain-entrypoint.sh"]
