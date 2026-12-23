#ifndef MENU_TYPE_H
#define MENU_TYPE_H

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>

#define LCD_STRING_LEN 0x20
#define LCD_NUM_STRINGS 2

typedef enum {
    MENU_TREE_TYPE_NONE = 0,
    MENU_TREE_TYPE_BRANCH = 1,
    MENU_TREE_TYPE_LEAF = 2,
    MENU_TREE_TYPE_COUNT = 3
} menu_tree_type_t;

typedef enum {
    MENU_CATEGORY_NONE = 0,
    MENU_CATEGORY_STRING_FIXED = 1,
    MENU_CATEGORY_DWORD_FACTOR = 2,
    MENU_CATEGORY_DWORD_SIMPLE = 3,
    MENU_CATEGORY_CALLBACK_CALLBACK = 4,
    MENU_CATEGORY_COUNT = 5
} menu_category_t;

typedef enum {
    MENU_ID_ROOT = 0,
    
    MENU_ID_ENABLE = 1,
    
    MENU_ID_OPTIONS = 2,
    
    MENU_ID_PERIOD = 3,
    
    MENU_ID_LEG_A = 4,
    
    MENU_ID_LEG_A_WIDTH = 5,
    
    MENU_ID_LEG_B = 6,
    
    MENU_ID_LEG_B_ENABLE = 7,
    
    MENU_ID_LEG_B_DELAY = 8,
    
    MENU_ID_LEG_B_WIDTH = 9,
    
    MENU_ID_CHANNEL_0 = 10,
    
    MENU_ID_CH0_ENABLE = 11,
    
    MENU_ID_CH0_DELAY = 12,
    
    MENU_ID_CH0_WIDTH = 13,
    
    MENU_ID_CHANNEL_1 = 14,
    
    MENU_ID_CH1_ENABLE = 15,
    
    MENU_ID_CH1_DELAY = 16,
    
    MENU_ID_CH1_WIDTH = 17,
    
    MENU_ID_CHANNEL_2 = 18,
    
    MENU_ID_CH2_ENABLE = 19,
    
    MENU_ID_CH2_DELAY = 20,
    
    MENU_ID_CH2_WIDTH = 21,
    
    MENU_ID_CHANNEL_3 = 22,
    
    MENU_ID_CH3_ENABLE = 23,
    
    MENU_ID_CH3_DELAY = 24,
    
    MENU_ID_CH3_WIDTH = 25,
    
    MENU_ID_CHANNEL_4 = 26,
    
    MENU_ID_CH4_ENABLE = 27,
    
    MENU_ID_CH4_DELAY = 28,
    
    MENU_ID_CH4_WIDTH = 29,
    
    MENU_ID_CHANNEL_5 = 30,
    
    MENU_ID_CH5_ENABLE = 31,
    
    MENU_ID_CH5_DELAY = 32,
    
    MENU_ID_CH5_WIDTH = 33,
    
    MENU_ID_CHANNEL_6 = 34,
    
    MENU_ID_CH6_ENABLE = 35,
    
    MENU_ID_CH6_DELAY = 36,
    
    MENU_ID_CH6_WIDTH = 37,
    
    MENU_ID_CHANNEL_7 = 38,
    
    MENU_ID_CH7_ENABLE = 39,
    
    MENU_ID_CH7_DELAY = 40,
    
    MENU_ID_CH7_WIDTH = 41,
    
    MENU_ID_CHANNEL_8 = 42,
    
    MENU_ID_CH8_ENABLE = 43,
    
    MENU_ID_CH8_DELAY = 44,
    
    MENU_ID_CH8_WIDTH = 45,
    
    MENU_ID_CHANNEL_9 = 46,
    
    MENU_ID_CH9_ENABLE = 47,
    
    MENU_ID_CH9_DELAY = 48,
    
    MENU_ID_CH9_WIDTH = 49,
    
    MENU_ID_CHANNEL_10 = 50,
    
    MENU_ID_CH10_ENABLE = 51,
    
    MENU_ID_CH10_DELAY = 52,
    
    MENU_ID_CH10_WIDTH = 53,
    
    MENU_ID_CHANNEL_11 = 54,
    
    MENU_ID_CH11_ENABLE = 55,
    
    MENU_ID_CH11_DELAY = 56,
    
    MENU_ID_CH11_WIDTH = 57,
    
    MENU_ID_ANODE = 58,
    
    MENU_ID_ANODE_ENABLE = 59,
    
    MENU_ID_ANODE_PERIOD = 60,
    
    MENU_ID_ANODE_DELAY = 61,
    
    MENU_ID_ANODE_DURATION = 62,
    
    MENU_ID_ANODE_DEADTIME = 63,
    
    MENU_ID_ERRORS = 64,
    
    MENU_ID_COUNT = 65
} menu_id_t;

typedef enum {
    MENU_EVENT_NONE = 0,
    MENU_EVENT_CHANGE_VALUE = 1,
    MENU_EVENT_FOCUSED = 2,
    MENU_EVENT_UNFOCUSED = 3,
    MENU_EVENT_START_EDIT = 4,
    MENU_EVENT_STOP_EDIT = 5,
    MENU_EVENT_COUNT = 6
} menu_event_t;

typedef enum {
    MENU_STATE_NONE = 0,
    MENU_STATE_NAVIGATION = 1,
    MENU_STATE_EDIT = 2,
    MENU_STATE_COUNT = 3
} menu_state_t;

// Базовые структуры (только forward declarations)
typedef struct menu_context menu_context_t;
typedef struct menu_node menu_node_t;
typedef struct menu_node_config menu_node_config_t;
typedef struct menu_node_value menu_node_value_t;
typedef struct menu_node_name menu_node_name_t;

#endif /* MENU_TYPE_H */