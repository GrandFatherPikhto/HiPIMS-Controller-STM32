#include <assert.h>
#include <stdio.h>

#include "menu_context.h"
#include "menu_tree.h"
#include "menu_config.h"
#include "menu_data_tree.h"
#include "menu_navigate.h"
#include "menu_edit.h"
#include "menu_value.h"

static int commits;

static void on_period_event(menu_context_t *ctx, menu_id_t id, menu_event_t event)
{
    assert(id == MENU_ID_PERIOD);
    if (event == MENU_EVENT_STOP_EDIT) {
        assert(ctx->state == MENU_STATE_NAVIGATION);
        commits++;
    }
}

int main(void)
{
    menu_node_config_t configs[MENU_ID_COUNT] = {0};
    menu_context_t ctx = {0};
    ctx.nodes = menu_data_get_tree();
    ctx.configs = configs;
    ctx.state = MENU_STATE_NAVIGATION;
    assert(menu_data_get_first_id() == MENU_ID_ENABLE);

    for (int id = MENU_ID_ROOT + 1; id < MENU_ID_COUNT; id++) {
        ctx.current = (menu_id_t)id;
        menu_id_t parent = ctx.nodes[id].parent;
        menu_navigate_handle_back(&ctx, (menu_id_t)id);
        assert(ctx.current == (parent == MENU_ID_ROOT ? id : parent));
        assert(ctx.current != MENU_ID_ROOT);
    }

    configs[MENU_ID_PERIOD].event_cb = on_period_event;
    ctx.current = MENU_ID_PERIOD;
    ctx.state = MENU_STATE_EDIT;
    menu_navigate_handle_back(&ctx, ctx.current);
    assert(commits == 1 && ctx.current == MENU_ID_PERIOD && ctx.dirty);
    menu_navigate_handle_back(&ctx, ctx.current);
    assert(commits == 1 && ctx.current == MENU_ID_OPTIONS);
    menu_navigate_handle_back(&ctx, ctx.current);
    assert(ctx.current == MENU_ID_OPTIONS);

    ctx.current = MENU_ID_ANODE;
    menu_navigate_handle_enter(&ctx, ctx.current);
    assert(ctx.current == MENU_ID_ANODE_ENABLE);
    menu_navigate_handle_back(&ctx, ctx.current);
    assert(ctx.current == MENU_ID_ANODE);
    menu_navigate_handle_back(&ctx, ctx.current);
    assert(ctx.current == MENU_ID_OPTIONS);

    configs[MENU_ID_PERIOD].event_cb = NULL;
    ctx.current = MENU_ID_ENABLE;
    menu_navigate_handle_position(&ctx, ctx.current, 1);
    assert(ctx.current == MENU_ID_OPTIONS);
    menu_navigate_handle_enter(&ctx, ctx.current);
    assert(ctx.current == MENU_ID_PERIOD);
    menu_navigate_handle_position(&ctx, ctx.current, 1);
    assert(ctx.current == MENU_ID_LEG_A);
    menu_navigate_handle_position(&ctx, ctx.current, -1);
    assert(ctx.current == MENU_ID_PERIOD);

    menu_node_value_t values[MENU_ID_COUNT] = {0};
    ctx.values = values;
    ctx.current = MENU_ID_ENABLE;
    ctx.state = MENU_STATE_EDIT;
    configs[MENU_ID_ENABLE].data.string_fixed.count = 3;
    configs[MENU_ID_ENABLE].position_cb = string_fixed_position_cyclic_cb;
    for (int i = 1; i <= 3; ++i) {
        menu_navigate_handle_position(&ctx, ctx.current, 1);
        assert(values[MENU_ID_ENABLE].data.string_fixed.idx == i % 3);
    }

    puts("Navigation, back and clockwise Off/On/Test passed.");
    return 0;
}


