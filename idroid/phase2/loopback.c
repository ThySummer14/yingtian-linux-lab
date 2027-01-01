// SPDX-License-Identifier: GPL-3.0-or-later
// Read only the route that Darwin would choose for a loopback address.
// Record no interface identifiers, process data, or machine-specific clients.
// ABI numbers and TLV layout: iDroid tests/abi/necp.c and Darwin bsd/net/necp.h.
#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#pragma clang diagnostic ignored "-Wdeprecated-declarations"

static int observe(const char *name, int type, int family, const char *address) {
    unsigned char params[34] = {0}, request[16] = {0}, out[2048] = {0};
    const int prefix = type == 13 || type == 12;
    const int size = 5 + prefix + 28;
    params[0] = type;
    params[1] = size - 5;
    unsigned char *ep = params + 5 + prefix;
    ep[0] = family == AF_INET ? 16 : 28;
    ep[1] = family;
    if (inet_pton(family, address, ep + (family == AF_INET ? 4 : 8)) != 1) return 2;
    int fd = syscall(501, 0);
    if (fd < 0) return 3;
    if (syscall(502,fd,1,request,sizeof request,params,(size_t)size)) {
        close(fd);return 4;
    }
    const int bytes = syscall(502,fd,4,request,sizeof request,out,sizeof out);
    syscall(502,fd,2,request,sizeof request,NULL,(size_t)0);
    close(fd);
    if (bytes <= 0 || bytes > (int)sizeof out) return 5;
    uint32_t flags=0, mtu=0, index=0;
    for (size_t pos=0;pos+5<=(size_t)bytes;) {
        unsigned char key=out[pos];
        uint32_t len=0;
        memcpy(&len,out+pos+1,4);
        pos+=5;
        if (len > (size_t)bytes-pos) return 6;
        if (len==4) {
            if (key==7) memcpy(&flags,out+pos,4);
            if (key==5) memcpy(&index,out+pos,4);
            if (key==10) memcpy(&mtu,out+pos,4);
        }
        pos+=len;
    }
    printf("%s %d %u %u %d\n",name,type,flags,mtu,index!=0 && index==if_nametoindex("lo0"));
    return 0;
}

int main(void) {
    const int tags[] = {13,201,12};
    for (int i=0;i<3;i++) {
        if (observe("ipv4",tags[i],AF_INET,"127.0.0.1") ||
            observe("ipv6",tags[i],AF_INET6,"::1") ||
            observe("mapped",tags[i],AF_INET6,"::ffff:127.0.0.1")) return 1;
    }
    return 0;
}
