#include <assert.h>
#include <limits.h>
#include <stdio.h>
#include "menu_context.h"
#include "menu_config.h"
#include "menu_data_tree.h"
#include "menu_edit.h"
#include "menu_navigate.h"
#include "menu_value.h"

int main(void)
{
    menu_node_config_t configs[MENU_ID_COUNT] = {0};
    menu_node_value_t values[MENU_ID_COUNT] = {0};
    menu_context_t ctx = {0};
    ctx.nodes = menu_data_get_tree();
    ctx.configs = configs;
    ctx.values = values;

    assert(menu_navigate_get_sibling(&ctx, MENU_ID_PERIOD, 1) == MENU_ID_LEG_A);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_LEG_A, 1) == MENU_ID_LEG_B);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_LEG_A, -1) == MENU_ID_PERIOD);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_PERIOD, -1) == MENU_ID_PERIOD);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_PERIOD, INT8_MIN) == MENU_ID_PERIOD);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_ANODE, 1) == MENU_ID_ANODE);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_PERIOD, INT8_MAX) == MENU_ID_ANODE);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_PERIOD, 0) == MENU_ID_COUNT);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_CH0_ENABLE, -1) == MENU_ID_CH0_WIDTH);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_CH0_WIDTH, 1) == MENU_ID_CH0_ENABLE);
    assert(menu_navigate_get_sibling(&ctx, MENU_ID_CH0_ENABLE, INT8_MIN) == MENU_ID_CH0_DELAY);

    configs[MENU_ID_ENABLE].data.string_fixed.count = 2;
    for (int i = 1; i <= 2; ++i) {
        string_fixed_position_cyclic_cb(&ctx, MENU_ID_ENABLE, 1);
        assert(values[MENU_ID_ENABLE].data.string_fixed.idx == i % 2);
    }

    puts("PASS: generated C direction, list boundaries, INT8_MIN/MAX and Enable rotation");
    return 0;
}

