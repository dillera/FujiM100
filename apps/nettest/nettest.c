/* NETTEST.CO - step 3 check: HTTP GET and app keys through the fujinet-lib
 * shim, the same calls 5cardstud makes. tools/net_test.py serves the files
 * and checks the screen. */
#include <stdio.h>
#include <string.h>
#include <fujinet-network.h>
#include <fujinet-fuji.h>

#ifndef BASE_URL
#define BASE_URL "N:http://127.0.0.1:8099/"
#endif

static uint8_t buf[300];

static void get(const char *url)
{
    uint16_t len = 0, sum = 0, i;
    int16_t n;
    FN_ERR e = network_open(url, OPEN_MODE_HTTP_GET_H, OPEN_TRANS_NONE);
    if (e != FN_ERR_OK) {
        printf("open err %u dev %02X\r", e, fn_network_error);
        return;
    }
    while ((n = network_read(url, buf, sizeof(buf))) > 0) {
        for (i = 0; i < (uint16_t)n; i++) sum += buf[i];
        len += n;
    }
    printf("len %u sum %u", len, sum);
    if (n < 0) printf(" err %02X", fn_network_error);
    printf("\r");
    network_close(url);
}

int main(void)
{
    static uint8_t val[65];
    static const char text[] = "player-m100";
    uint16_t count;

    printf("init %u GET ", network_init());
    get(BASE_URL "net.bin");
    printf("404 ");
    get(BASE_URL "nosuch.bin");

    if (network_open(BASE_URL "data.json", OPEN_MODE_HTTP_GET, OPEN_TRANS_NONE) == FN_ERR_OK &&
        network_json_parse(BASE_URL "data.json") == FN_ERR_OK) {
        int16_t r = network_json_query(BASE_URL "data.json", "/current/temperature_2m", (char *)buf);
        printf("json %s", buf);
        if (r <= 0) printf(" r%d e%02X", r, fn_network_error);
        network_json_query(BASE_URL "data.json", "/daily/time/1", (char *)buf);
        printf(" %s\r", buf);
        network_close(BASE_URL "data.json");
    }

    fuji_set_appkey_details(0x1234, 1, DEFAULT);
    fuji_write_appkey(7, 0, NULL);                  /* start clean */
    count = 99;
    printf("key0 %u %u", fuji_read_appkey(7, &count, val), count);
    fuji_write_appkey(7, strlen(text), (uint8_t *)text);
    count = 0;
    fuji_read_appkey(7, &count, val);
    val[count] = 0;
    printf(" key1 %s\r", val);
    fuji_write_appkey(7, 0, NULL);                  /* leave the store as found */
    printf("key2 %u NETTEST DONE\r", fuji_read_appkey(7, &count, val));
    return 0;
}
